"""Ghi lại model nào đã chạy ra một số đo, để không so nhầm hai lần đo ở hai môi trường khác nhau (issue #57).

Ngày 17/12/2026 trat-extract bản mới bị chấm thấp hơn bản cũ 13 văn bản ở số ký hiệu, nhưng chỗ sai lại là chữ OCR
("834QQ-TTg" thay cho "834/QĐ-TTg"): máy để trat-ocr v1 còn lần đo trước chạy trat-ocr v6. Nhìn vào tệp kết quả không
thấy được điều đó, vì nó chỉ ghi con số.

Nay mọi script chấm gọi `snapshot()` rồi ghi vào kết quả dưới khoá "env". `compare()` đọc hai kết quả và nói chúng có
so được với nhau không: hai lần đo chỉ so được khi mọi model đều trùng, trừ chính model đang đem ra so.

    from trat.provenance import snapshot
    json.dump({**res, "env": snapshot()}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
"""
import hashlib
import subprocess
from pathlib import Path

from server import releases
from server.releases import MODEL

MODELS = ("trat-ocr", "trat-extract", "trat-classify", "trat-sign-layout", "trat-related")


def digest(path: Path) -> str:
    """8 ký tự đầu của md5. Thư mục thì băm tên và nội dung từng tệp con theo thứ tự tên, để model nhiều tệp
    (BamiBERT: config, weights, tokenizer) vẫn ra một chuỗi."""
    h = hashlib.md5()
    files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
    for item in files:
        h.update(item.name.encode("utf-8"))
        h.update(item.read_bytes())
    return h.hexdigest()[:8]


def code_version() -> dict:
    """Commit của cây mã và việc còn thay đổi chưa commit hay không; không phải kho Git thì để None."""
    try:
        root = Path(__file__).resolve().parent.parent
        run = lambda *args: subprocess.run(args, cwd=root, capture_output=True, text=True, timeout=30).stdout.strip()
        commit = run("git", "rev-parse", "--short", "HEAD")
        return {"commit": commit or None, "dirty": bool(run("git", "status", "--porcelain"))}
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "dirty": None}


def snapshot() -> dict:
    """Bản đang dùng của từng model trat-*, kèm md5 của tệp weights thật sự nằm trên đĩa.

    Lấy md5 chứ không chỉ lấy tên bản, vì tên bản trong releases.json sửa tay được, còn md5 thì nói đúng tệp nào đã
    chạy. Tệp không có trên đĩa thì ghi "thiếu"."""
    out: dict = {"code": code_version(), "models": {}}
    for name in MODELS:
        version = releases.active(name)
        if not version:
            out["models"][name] = None
            continue
        parts = {}
        for part, relative in (version.get("paths") or {}).items():
            target = MODEL / relative
            parts[part] = {"path": relative, "md5": digest(target) if target.exists() else "thiếu"}
        for part, relative in (version.get("links") or {}).items():
            target = MODEL / relative
            parts[part] = {"path": relative, "md5": digest(target) if target.exists() else "thiếu"}
        out["models"][name] = {"version": version["version"], "parts": parts}
    return out


def fingerprint(env: dict, model: str) -> str:
    """Chuỗi nhận dạng một model trong một lần đo: bản và md5 từng phần, để so hai lần đo bằng phép so chuỗi."""
    item = (env.get("models") or {}).get(model)
    if not item:
        return "không có"
    parts = ",".join(f"{k}={v['md5']}" for k, v in sorted(item["parts"].items()))
    return f"{item['version']}[{parts}]"


def compare(left: dict, right: dict, about: str) -> list[str]:
    """Hai lần đo có so được với nhau không, khi đang đem model `about` ra so.

    Trả danh sách câu nói rõ chỗ khác nhau; danh sách rỗng nghĩa là so được. Model `about` được phép khác, vì đó chính
    là thứ đang so; mọi model khác mà khác bản thì con số không so được. Cây mã khác commit thì nhắc, không chặn, vì
    phần lớn commit không đụng tới đường chạy của số đo."""
    notes = []
    for name in MODELS:
        if name == about:
            continue
        a, b = fingerprint(left, name), fingerprint(right, name)
        if a != b:
            notes.append(f"{name} khác nhau: bản trái {a}, bản phải {b}")
    a, b = (left.get("code") or {}), (right.get("code") or {})
    if a.get("commit") != b.get("commit"):
        notes.append(f"cây mã khác commit: {a.get('commit')} và {b.get('commit')}")
    if a.get("dirty") or b.get("dirty"):
        notes.append("một trong hai lần đo chạy trên cây mã còn thay đổi chưa commit")
    return notes
