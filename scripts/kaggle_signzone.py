"""Chạy trên Kaggle (GPU T4): train tiếp model tìm vùng ký (trat.signnet) rồi chạy nó trên các bộ test.

Không chạy ở máy. Kaggle CLI đẩy tệp này thành một kernel kèm hai dataset riêng tư: bộ nhãn đã train trat-sign-layout v2
(thư mục m1, model gốc init/zones.pt) và bộ nhãn trang mẫu biểu chưa ký (forms) kèm code (code/trat, code/scripts),
các bộ test (tests/<tên>/<nhãn>.jsonl cùng ảnh) và config.json:

    kaggle kernels push -p <thư mục có tệp này và kernel-metadata.json>

config.json đặt tham số train ("data": danh sách thư mục nhãn, "<thư mục>*N" để lặp trang train N lần; "args": các option
còn lại của scripts.train_signzone) và "tests": danh sách tệp nhãn test, đường dẫn tương đối tới dataset forms. Model
ra /kaggle/working/zones.pt; dự đoán của model gốc và model mới trên từng bộ test ra
/kaggle/working/pred_<bộ test>_<init|new>.jsonl, chấm ở máy bằng scripts.bench_signzone.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

INPUT = Path("/kaggle/input")
BASE = next(INPUT.rglob("init/zones.pt")).parent.parent
FORMS = next(INPUT.rglob("code/trat/signnet.py")).parent.parent.parent
# OVERRIDE ghi đè từng khoá của config.json, để đổi tham số giữa hai lượt train mà khỏi tải lại dataset
OVERRIDE: dict = {}
CONFIG = {**json.loads((FORMS / "config.json").read_text()), **OVERRIDE}
WORK = Path("/kaggle/working")
CODE = Path("/tmp/code")


def sh(cmd: str) -> None:
    print("$", cmd, flush=True)
    subprocess.run(cmd, shell=True, check=True, cwd=CODE)


def folder(spec: str) -> str:
    """"m1*1" thành đường dẫn thật trong dataset base hay forms, giữ phần "*N"."""
    name, star, times = spec.partition("*")
    path = BASE / name if (BASE / name).exists() else FORMS / name
    return f"{path}{star}{times}"


def predict_all(model: Path, tag: str) -> None:
    sys.path.insert(0, str(CODE))
    import torch
    from PIL import Image
    from trat.signnet import SignNet, predict
    saved = torch.load(model, map_location="cpu", weights_only=False)
    net = SignNet(saved["dim"], saved["layers"], levels=saved.get("levels", 1), size=tuple(saved["size"]))
    net.load_state_dict(saved["state"])
    net.to("cuda:0").eval()
    for test in CONFIG["tests"]:
        labels = FORMS / test
        name = labels.parent.name
        rows = [json.loads(l) for l in labels.read_text(encoding="utf-8").splitlines() if l.strip()]
        with open(WORK / f"pred_{name}_{tag}.jsonl", "w", encoding="utf-8") as f:
            for row in rows:
                image = Image.open(labels.parent / row["image"]).convert("RGB")
                with torch.no_grad():
                    boxes = predict(net, image, "cuda:0", threshold=0.05)
                f.write(json.dumps({"image": row["image"], "boxes": boxes}, ensure_ascii=False) + "\n")
        print("đã đoán", name, len(rows), "trang bằng", tag, flush=True)


def main() -> None:
    shutil.copytree(FORMS / "code", CODE, dirs_exist_ok=True)
    sh("pip install -q pypdfium2==5.15.2")
    data = " ".join(f'"{folder(d)}"' for d in CONFIG["data"])
    out = WORK / "zones.pt"
    sh(f'python -u -m scripts.train_signzone {data} {out} --init {BASE / "init/zones.pt"} {CONFIG["args"]}')
    predict_all(BASE / "init/zones.pt", "init")
    predict_all(out, "new")


if __name__ == "__main__":
    main()
