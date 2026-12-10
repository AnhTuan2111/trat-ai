"""Lưu và nạp checkpoint để train chạy tiếp được khi phiên trên Kaggle, Colab hay Lightning AI bị cắt (issue #33).

Một checkpoint là thư mục <dir>/last gồm state.pt (optimizer, scheduler, GradScaler, bước, epoch, điểm tốt nhất, trạng thái
random, vị trí trong dữ liệu) và weights do script train tự ghi (save_pretrained hay torch.save). Thư mục được ghi ra tên
tạm rồi mới đổi tên, nên phiên bị cắt lúc đang ghi không làm hỏng bản trước.

Máy ảo của các nền tảng bị xoá khi hết phiên, nên checkpoint còn được đẩy lên một repo private trên Hugging Face
(--hub-repo, token ở biến HF_TOKEN hay ~/.cache/huggingface/token). Phiên sau, dù chạy ở nền tảng khác, tải bản mới nhất
về rồi chạy tiếp từ bước đó.
"""
import os
import platform
import random
import shutil
import time
from pathlib import Path

import numpy as np
import torch


def where() -> str:
    """Tên nền tảng đang chạy, ghi vào báo cáo cạnh model theo quyết định 0003."""
    if os.environ.get("KAGGLE_KERNEL_RUN_TYPE"):
        return "kaggle"
    if os.environ.get("COLAB_RELEASE_TAG"):
        return "colab"
    if any(k.startswith("LIGHTNING_CLOUD") for k in os.environ):
        return "lightning"
    if os.environ.get("TRAT_PLATFORM"):
        return os.environ["TRAT_PLATFORM"]
    return platform.node()


def gpu_name() -> str:
    return torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"


def rng_state() -> dict:
    state = {"python": random.getstate(), "numpy": np.random.get_state(), "torch": torch.get_rng_state()}
    if torch.cuda.is_available():
        state["cuda"] = torch.cuda.get_rng_state_all()
    return state


def set_rng_state(state: dict) -> None:
    random.setstate(state["python"])
    np.random.set_state(state["numpy"])
    torch.set_rng_state(state["torch"])
    if "cuda" in state and torch.cuda.is_available():
        torch.cuda.set_rng_state_all(state["cuda"])


def save(ckpt_dir: Path, state: dict, write_weights) -> Path:
    """Ghi <ckpt_dir>/last. write_weights(folder) ghi weights của model vào folder."""
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    tmp, last, old = ckpt_dir / "last.tmp", ckpt_dir / "last", ckpt_dir / "last.old"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    write_weights(tmp)
    torch.save({**state, "rng": rng_state(), "saved_at": time.time(), "platform": where(), "gpu": gpu_name()},
               tmp / "state.pt")
    if last.exists():
        shutil.rmtree(old, ignore_errors=True)
        last.rename(old)
    tmp.rename(last)
    shutil.rmtree(old, ignore_errors=True)
    return last


def load(ckpt_dir: Path) -> dict | None:
    """Trả state đã lưu (kèm "folder" để nạp weights), hoặc None khi chưa có checkpoint."""
    last = ckpt_dir / "last"
    if not (last / "state.pt").exists():
        return None
    state = torch.load(last / "state.pt", map_location="cpu", weights_only=False)
    set_rng_state(state.pop("rng"))
    state["folder"] = last
    return state


def push(ckpt_dir: Path, repo: str) -> None:
    from huggingface_hub import HfApi
    api = HfApi()
    api.create_repo(repo, private=True, exist_ok=True)
    api.upload_folder(folder_path=str(ckpt_dir / "last"), path_in_repo="last", repo_id=repo,
                      commit_message=f"checkpoint {where()} {time.strftime('%Y-%m-%d %H:%M')}")
    # Mỗi lần đẩy là một commit; gộp lịch sử để các bản cũ không chiếm dung lượng repo.
    api.super_squash_history(repo)


def pull(ckpt_dir: Path, repo: str) -> bool:
    """Tải checkpoint mới nhất từ repo về <ckpt_dir>/last; repo chưa có thì trả False."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import EntryNotFoundError, RepositoryNotFoundError
    try:
        snapshot_download(repo, local_dir=str(ckpt_dir), allow_patterns=["last/*"])
    except (RepositoryNotFoundError, EntryNotFoundError):
        return False
    return (ckpt_dir / "last" / "state.pt").exists()
