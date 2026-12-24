"""Xuất một bản BamiBERT của trat/docmodel.py sang ONNX, để cụm chạy bằng ONNX Runtime thay cho torch (issue #67).

    python -m scripts.export_onnx model/releases/trat-extract/v5/fields --out <thư mục>/model.onnx
    python -m scripts.export_onnx model/releases/trat-extract/v5/type --out <thư mục>/model.onnx

Tệp ra đặt tên model.onnx cạnh config.json của bản model thì docmodel.DocModels tự dùng. Xuất xong, script chạy cả hai bản
trên cùng các dãy token rồi in độ lệch lớn nhất của logits; lệch quá 0,001 thì dừng với mã lỗi. Cần gói `onnx`, chỉ
dùng lúc xuất nên không nằm trong requirements.txt.
"""
import argparse
import json
import time
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, help="thư mục có config.json và model.safetensors")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    import numpy as np
    import onnxruntime
    import torch
    from transformers import AutoModelForSequenceClassification, AutoModelForTokenClassification

    kind = json.loads((args.folder / "config.json").read_text(encoding="utf-8"))["architectures"][0]
    loader = AutoModelForTokenClassification if "TokenClassification" in kind else AutoModelForSequenceClassification
    model = loader.from_pretrained(args.folder, attn_implementation="eager").eval()

    class Logits(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.model = model

        def forward(self, ids):
            # mặt nạ toàn 0 vì mỗi lần chỉ chạy một văn bản, không có token đệm
            n = ids.shape[1]
            return self.model(input_ids=ids, attention_mask=torch.zeros((ids.shape[0], 1, n, n), dtype=torch.float32)).logits

    torch.backends.mha.set_fastpath_enabled(False)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    sample = torch.randint(5, 1000, (1, 300))
    with torch.no_grad():
        torch.onnx.export(Logits().eval(), (sample,), str(args.out), input_names=["ids"], output_names=["logits"],
                          dynamic_axes={"ids": {0: "batch", 1: "tokens"}}, opset_version=17, dynamo=False)
    model.eval()   # torch.onnx.export có thể bật lại dropout, so khi ấy thì lệch cả 0,7

    session = onnxruntime.InferenceSession(str(args.out), providers=["CPUExecutionProvider"])
    worst = 0.0
    for length in (3, 64, 300, 1282):
        ids = torch.randint(5, 1000, (1, length))
        started = time.time()
        ours = session.run(None, {"ids": ids.numpy()})[0]
        middle = time.time()
        with torch.inference_mode():
            theirs = model(input_ids=ids).logits.numpy()
        gap = float(np.abs(ours - theirs).max())
        worst = max(worst, gap)
        print(f"{length} token: lệch {gap:.1e}, ONNX Runtime {middle - started:.2f} giây, torch {time.time() - middle:.2f} giây")
    if worst > 1e-3:
        raise SystemExit(f"bản ONNX lệch {worst:.1e}, không dùng được")


if __name__ == "__main__":
    main()
