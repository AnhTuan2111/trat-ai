"""Train LoRA cho Gemma 4 E2B trả lời từ đoạn trích (issue #43), chạy trên Kaggle (GPU T4) bằng Unsloth.

Không chạy ở máy. Kaggle CLI đẩy tệp này thành kernel kèm dataset trat-rag-sft-train chứa train.jsonl và val.jsonl do
`python -m scripts.rag_sft assemble` dựng:

    kaggle kernels push -p <thư mục có tệp này và kernel-metadata.json> --accelerator NvidiaTeslaT4

Mỗi --save-steps bước, Trainer lưu checkpoint vào /kaggle/working/ckpt. Phiên bị cắt thì đẩy lại kernel với chính nó
trong kernel_sources: script tìm checkpoint mới nhất trong /kaggle/input, chép về rồi chạy tiếp (issue #33). Train xong
thì lưu adapter LoRA và xuất GGUF Q4_K_M cho llama-server.

Loss chỉ tính trên câu trả lời của model (train_on_responses_only), không tính trên đoạn trích và câu hỏi.
"""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

WORK = Path("/kaggle/working")
CKPT = WORK / "ckpt"
CONFIG = {"model": "unsloth/gemma-4-E2B-it", "epochs": 2, "lr": 1e-4, "r": 16, "batch": 1, "accum": 8,
          "max_len": 2048, "save_steps": 100, "max_minutes": 660, "limit": 0}


def sh(cmd: str) -> None:
    print("$", cmd, flush=True)
    subprocess.run(cmd, shell=True, check=True)


def latest_checkpoint() -> Path | None:
    """Checkpoint mới nhất của phiên trước, nếu kernel được gắn chính output của nó làm input."""
    found = sorted(Path("/kaggle/input").rglob("checkpoint-*/trainer_state.json"),
                   key=lambda p: int(p.parent.name.split("-")[1]))
    if not found:
        return None
    src = found[-1].parent
    dst = CKPT / src.name
    if not dst.exists():
        shutil.copytree(src, dst)
    return dst


def main() -> None:
    data = next(Path("/kaggle/input").rglob("train.jsonl")).parent
    if (data / "config.json").exists():
        CONFIG.update(json.loads((data / "config.json").read_text()))
    print(CONFIG, flush=True)
    sh("nvidia-smi")
    sh(f"{sys.executable} -m pip install -q unsloth")

    # Unsloth phải import trước trl, transformers để kịp vá các lớp của chúng.
    from unsloth import FastModel
    from unsloth.chat_templates import get_chat_template, train_on_responses_only
    from datasets import Dataset
    from transformers import TrainerCallback
    from trl import SFTConfig, SFTTrainer

    model, tokenizer = FastModel.from_pretrained(model_name=CONFIG["model"], dtype=None,
                                                 max_seq_length=CONFIG["max_len"], load_in_4bit=False,
                                                 full_finetuning=False)
    model = FastModel.get_peft_model(model, finetune_vision_layers=False, finetune_language_layers=True,
                                     finetune_attention_modules=True, finetune_mlp_modules=True, r=CONFIG["r"],
                                     lora_alpha=CONFIG["r"], lora_dropout=0, bias="none", random_state=43,
                                     use_gradient_checkpointing="unsloth")
    tokenizer = get_chat_template(tokenizer, chat_template="gemma-4")

    def load(name: str) -> Dataset:
        rows = [json.loads(l) for l in (data / name).read_text(encoding="utf-8").splitlines() if l.strip()]
        if CONFIG["limit"]:
            rows = rows[:CONFIG["limit"]]
        texts = [tokenizer.apply_chat_template(r["messages"], tokenize=False, add_generation_prompt=False)
                 .removeprefix("<bos>") for r in rows]
        return Dataset.from_dict({"text": texts})

    train, val = load("train.jsonl"), load("val.jsonl")
    print("train", len(train), "val", len(val), flush=True)
    print(train[0]["text"][-600:], flush=True)

    deadline = time.time() + CONFIG["max_minutes"] * 60

    class Deadline(TrainerCallback):
        # Kaggle cắt phiên sau 12 giờ; dừng trước đó và lưu checkpoint để phiên sau chạy tiếp.
        def on_step_end(self, args, state, control, **kw):
            if time.time() > deadline:
                control.should_save = True
                control.should_training_stop = True
                print("hết giờ ở bước", state.global_step, flush=True)

    trainer = SFTTrainer(model=model, tokenizer=tokenizer, train_dataset=train, eval_dataset=val,
                         callbacks=[Deadline()],
                         args=SFTConfig(dataset_text_field="text", per_device_train_batch_size=CONFIG["batch"],
                                        gradient_accumulation_steps=CONFIG["accum"], warmup_steps=20,
                                        num_train_epochs=CONFIG["epochs"], learning_rate=CONFIG["lr"],
                                        logging_steps=10, eval_strategy="steps", eval_steps=CONFIG["save_steps"],
                                        per_device_eval_batch_size=1, save_strategy="steps",
                                        save_steps=CONFIG["save_steps"], save_total_limit=1,
                                        output_dir=str(CKPT), optim="adamw_8bit", weight_decay=0.001,
                                        lr_scheduler_type="cosine", seed=43, report_to="none",
                                        max_length=CONFIG["max_len"]))
    trainer = train_on_responses_only(trainer, instruction_part="<|turn>user\n", response_part="<|turn>model\n")
    resume = latest_checkpoint()
    print("chạy tiếp từ", resume or "đầu", flush=True)
    trainer.train(resume_from_checkpoint=str(resume) if resume else None)
    (WORK / "history.json").write_text(json.dumps(trainer.state.log_history, indent=1))
    if trainer.state.global_step < trainer.state.max_steps:
        print("chưa xong, đẩy lại kernel để chạy tiếp", flush=True)
        return
    model.save_pretrained(str(WORK / "lora"))
    tokenizer.save_pretrained(str(WORK / "lora"))
    shutil.rmtree(CKPT, ignore_errors=True)
    # Xuất GGUF cần khoảng 21GB (bản merge 16-bit, bản f16, rồi q4_k_m) mà /kaggle/working chỉ còn chừng 19GB, nên
    # xuất ra /tmp rồi chỉ chép tệp q4_k_m về output. Unsloth ghi GGUF vào thư mục "<save_directory>_gguf" cạnh bản
    # merge, nên tìm trong mọi thư mục /tmp/gguf*.
    sh("df -h /kaggle/working /tmp")
    model.save_pretrained_gguf("/tmp/gguf", tokenizer, quantization_method="q4_k_m")
    (WORK / "gguf").mkdir(exist_ok=True)
    for f in Path("/tmp").glob("gguf*/*.gguf"):
        print(f, f.stat().st_size, flush=True)
        if "q4_k_m" in f.name.lower():
            shutil.copy2(f, WORK / "gguf" / f.name)
    for f in WORK.rglob("*"):
        print(f, f.stat().st_size if f.is_file() else "", flush=True)


if __name__ == "__main__":
    main()
