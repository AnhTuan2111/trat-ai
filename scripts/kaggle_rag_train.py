"""Chạy trên Kaggle (GPU T4): train e5 cho bước tìm đoạn bằng scripts/train_rag_embed.py (issue #36).

Không chạy ở máy. Kernel nhận hai nguồn: dataset trat-rag-train-code (thư mục trat/, scripts/train_rag_embed.py,
passages.jsonl) và output của kernel trat-rag-gen (q_gemma4-31b.jsonl). Token Hugging Face lấy từ secret HF_TOKEN của
Kaggle, gắn vào kernel một lần trong trình soạn notebook (Add-ons, Secrets).

Checkpoint đẩy lên repo private <HF user>/trat-rag-e5-ckpt. Phiên Kaggle bị cắt thì đẩy lại kernel: script tải checkpoint về
và train tiếp. Train xong, model nằm ở /kaggle/working/rag-e5-small và được đẩy lên <HF user>/trat-rag-e5.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

INPUT = Path("/kaggle/input")
WORK = Path("/kaggle/working")
CODE = next(INPUT.rglob("train_rag_embed.py")).parent.parent
QUESTIONS = next(INPUT.rglob("q_gemma4-31b.jsonl"))
PASSAGES = next(INPUT.rglob("passages.jsonl"))


def main() -> None:
    # Secret chỉ gắn được cho bản chạy từ trình soạn; bản đẩy bằng Kaggle CLI không đọc được thì bỏ phần Hugging Face,
    # checkpoint và model chỉ nằm ở /kaggle/working (output của kernel).
    user = ""
    try:
        from kaggle_secrets import UserSecretsClient
        os.environ["HF_TOKEN"] = UserSecretsClient().get_secret("HF_TOKEN")
        from huggingface_hub import HfApi
        user = HfApi().whoami()["name"]
    except Exception as e:
        print("không đọc được secret HF_TOKEN, chạy không có Hugging Face:", type(e).__name__, flush=True)
    repo = Path("/tmp/repo")
    shutil.copytree(CODE, repo, dirs_exist_ok=True)
    out = WORK / "rag-e5-small"
    cmd = [sys.executable, "-m", "scripts.train_rag_embed", "--passages", str(PASSAGES), "--questions", str(QUESTIONS),
           "--out", str(out), "--ckpt", str(WORK / "ckpt"), "--max-minutes", "600"]
    if user:
        cmd += ["--hub-repo", f"{user}/trat-rag-e5-ckpt"]
    print("$", " ".join(cmd), flush=True)
    code = subprocess.run(cmd, cwd=repo, env=dict(os.environ, TRAT_PLATFORM="kaggle")).returncode
    if code == 3:
        print("hết giờ phiên, checkpoint đã lên Hugging Face; đẩy lại kernel để train tiếp", flush=True)
        return
    if code:
        sys.exit(code)
    shutil.rmtree(WORK / "ckpt", ignore_errors=True)  # model cuối đã ở out, bỏ checkpoint cho output gọn
    if not user:
        return
    from huggingface_hub import HfApi
    api = HfApi()
    api.create_repo(f"{user}/trat-rag-e5", private=True, exist_ok=True)
    api.upload_folder(folder_path=str(out), repo_id=f"{user}/trat-rag-e5", commit_message="train xong trên Kaggle")
    print("đã đẩy model lên", f"{user}/trat-rag-e5", flush=True)


if __name__ == "__main__":
    main()
