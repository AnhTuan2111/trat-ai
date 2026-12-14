"""Chạy trên Kaggle (2 GPU T4): bật llama-server với từng model rồi gọi lệnh generate của rag_pairs.py hay rag_sft.py.

Không chạy ở máy. Kaggle CLI đẩy tệp này thành một kernel kèm dataset chứa passages.jsonl và rag_pairs.py:

    kaggle kernels push -p <thư mục có tệp này và kernel-metadata.json>

Tệp config.json trong dataset chọn model, số đoạn (mặc định thử ba model trên 20 đoạn) và script: "rag_pairs.py" sinh câu
hỏi (issue #36), "rag_sft.py" sinh câu trả lời mẫu từ tasks.jsonl (issue #43). Mỗi model tải về /tmp, chạy xong thì xoá để đỡ chỗ đĩa; câu hỏi ghi ra
/kaggle/working/q_<tên>.jsonl. llama.cpp lấy bản build sẵn b13097 cho CUDA 12.8, cùng bản đang chạy ở máy.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

RELEASE = "https://github.com/ggml-org/llama.cpp/releases/download/b13097/"
LLAMA_FILES = ["llama-b13097-bin-ubuntu-cuda-12.8-x64.tar.gz", "cudart-llama-b13097-bin-ubuntu-cuda-12.8-x64.tar.gz"]
# (tên, repo trên Hugging Face, tệp GGUF)
CANDIDATES = {
    "gemma4-26b-a4b": ("google/gemma-4-26B-A4B-it-qat-q4_0-gguf", "gemma-4-26B_q4_0-it.gguf"),
    "gemma4-31b": ("google/gemma-4-31B-it-qat-q4_0-gguf", "gemma-4-31B_q4_0-it.gguf"),
    "qwen36-35b-a3b": ("unsloth/Qwen3.6-35B-A3B-GGUF", "Qwen3.6-35B-A3B-UD-Q4_K_M.gguf"),
}
INPUT = next(Path("/kaggle/input").rglob("passages.jsonl")).parent
# config.json đặt cạnh passages.jsonl trong dataset chọn model, số đoạn và số request cùng lúc; không có thì chạy thử ba model.
CONFIG = {"models": ["gemma4-26b-a4b", "gemma4-31b", "qwen36-35b-a3b"], "limit": 20, "jobs": 4, "script": "rag_pairs.py"}
if (INPUT / "config.json").exists():
    CONFIG.update(json.loads((INPUT / "config.json").read_text()))
WORK = Path("/kaggle/working")
TMP = Path("/tmp/rag")
TMP.mkdir(parents=True, exist_ok=True)


def sh(cmd: str) -> None:
    print("$", cmd, flush=True)
    subprocess.run(cmd, shell=True, check=True)


def fetch(url: str, dest: Path) -> None:
    if not dest.exists():
        sh(f"curl -sL --retry 5 -o {dest} {url}")


def llama() -> Path:
    for name in LLAMA_FILES:
        fetch(RELEASE + name, TMP / name)
        sh(f"tar -xzf {TMP / name} -C {TMP}")
    server = next(TMP.rglob("llama-server"))
    server.chmod(0o755)
    # Hai tệp nén có thể bung ra hai thư mục khác nhau; llama-server cần thấy mọi thư viện .so, nếu thiếu thư viện CUDA
    # thì nó không báo lỗi mà lặng lẽ chạy bằng CPU (lần chạy đầu 45 giây một đoạn).
    libs = sorted({str(f.parent) for f in TMP.rglob("*.so*")})
    os.environ["LD_LIBRARY_PATH"] = ":".join(libs + [os.environ.get("LD_LIBRARY_PATH", "")])
    out = subprocess.run([str(server), "--list-devices"], capture_output=True, text=True)
    print(out.stdout, out.stderr, flush=True)
    if "CUDA" not in out.stdout + out.stderr:
        sys.exit("llama-server không thấy GPU CUDA")
    return server


def serve(server: Path, gguf: Path, jobs: int) -> subprocess.Popen:
    log = open(WORK / f"server_{gguf.stem}.log", "w")
    env = dict(os.environ)
    proc = subprocess.Popen([str(server), "-m", str(gguf), "--port", "8080", "-ngl", "99", "-c", str(4096 * jobs),
                             "-np", str(jobs), "--reasoning", "off", "-fa", "auto"], stdout=log, stderr=log, env=env)
    for _ in range(900):
        try:
            urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2)
            sh("nvidia-smi --query-gpu=index,memory.used --format=csv")
            return proc
        except Exception:
            if proc.poll() is not None:
                sys.exit(f"llama-server thoát, xem {log.name}")
            time.sleep(1)
    sys.exit("llama-server không lên sau 15 phút")


def main() -> None:
    sh("nvidia-smi")
    server = llama()
    for name in CONFIG["models"]:
        repo, fname = CANDIDATES[name]
        gguf = TMP / fname
        t = time.time()
        fetch(f"https://huggingface.co/{repo}/resolve/main/{fname}", gguf)
        print(name, "tải xong", round(time.time() - t), "giây", flush=True)
        proc = serve(server, gguf, CONFIG["jobs"])
        try:
            t = time.time()
            script = CONFIG["script"]
            extra, prefix = (f"--tasks {INPUT / 'tasks.jsonl'}", "a") if script == "rag_sft.py" else ("", "q")
            out = WORK / f"{prefix}_{name}.jsonl"
            # Phiên trước của kernel (gắn làm input) đã sinh dở thì chép sang để generate chạy tiếp, không sinh lại.
            prev = [f for f in Path("/kaggle/input").rglob(out.name) if f.parent != INPUT]
            if prev and not out.exists():
                shutil.copy(prev[0], out)
            sh(f"{sys.executable} {INPUT / script} generate --passages {INPUT / 'passages.jsonl'} {extra} "
               f"--out {out} --limit {CONFIG['limit']} --jobs {CONFIG['jobs']}")
            print(name, "sinh xong", round(time.time() - t), "giây", flush=True)
        finally:
            print("".join(open(WORK / f"server_{gguf.stem}.log").readlines()[-15:]), flush=True)
            proc.terminate()
            proc.wait()
            gguf.unlink()
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
