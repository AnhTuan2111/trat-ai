"""Sinh cặp câu hỏi và đoạn văn để fine-tune e5 cho bước tìm đoạn của chatbot hỏi đáp (issue #36).

    python -m scripts.rag_pairs passages --out out/rag/pairs/passages.jsonl   # chọn đoạn văn, chạy ở máy có datasets/docs
    python -m scripts.rag_pairs generate --passages <tệp> --out <tệp> --url http://127.0.0.1:8080 [--limit 20]
    python -m scripts.rag_pairs view --passages <tệp> --questions <tệp>       # in đoạn và câu hỏi để chấm tay

Đoạn văn lấy từ PDF có lớp text của datasets/docs, trừ mọi văn bản test và val của split-v5. Văn bản ngoài split-v5 cũng
được dùng, nên phải chặn bản trùng với văn bản test: bỏ văn bản có trích yếu trùng trích yếu một văn bản test, hoặc có
từ 20% khúc 60 ký tự trở lên nằm trong chữ của văn bản test (như bản dự thảo và bản hợp nhất của cùng một thông tư).
Mỗi văn bản lấy tối đa --per-doc đoạn, cắt 900 ký tự bước 700 như scripts/bench_rag.py.

Lệnh generate chỉ dùng thư viện chuẩn của Python, để chạy được trên Kaggle hay Colab cạnh llama-server mà không cần cài
gì thêm. Nó gửi từng đoạn tới API /v1/chat/completions và ghi mỗi dòng {"pid", "question", "raw"}; chạy lại thì bỏ qua
đoạn đã có câu hỏi, nên phiên bị cắt giữa chừng thì chạy tiếp được.
"""
import argparse
import json
import random
import re
import sys
import time
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DOCS = Path("datasets/docs")
PROMPT = """Dưới đây là một đoạn trích từ văn bản hành chính "{summary}".

<doan>
{text}
</doan>

Hãy đặt MỘT câu hỏi bằng tiếng Việt mà một cán bộ hay người dân có thể gõ vào ô tìm kiếm, và câu trả lời nằm trong đoạn
trích trên. Yêu cầu:
- Hỏi về một chi tiết cụ thể trong đoạn (con số, thời hạn, cơ quan chịu trách nhiệm, điều kiện, danh sách...).
- Diễn đạt bằng lời của người hỏi, không chép nguyên câu trong đoạn; tránh lặp lại quá ba chữ liền nhau của đoạn.
- Câu hỏi phải tự hiểu được khi đứng một mình: nêu tên văn bản, cơ quan hay sự việc nếu cần để biết đang hỏi về văn bản nào.
- Không hỏi về số trang, số đoạn, chữ ký hay nơi nhận.
Chỉ trả về câu hỏi, không giải thích."""


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip()


def chunks_of(text: str, size: int = 900, step: int = 700) -> list[str]:
    return [text[i:i + size] for i in range(0, max(1, len(text) - size + step), step)]


def doc_text(docid: str) -> str:
    import pypdfium2
    pdf = pypdfium2.PdfDocument(str(DOCS / f"pdf/{docid}.pdf"))
    return norm("\n".join(p.get_textpage().get_text_range() for p in pdf))


VN_MARKS = set("àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ")


def vn_ratio(text: str) -> float:
    # Tiếng Việt thật có khoảng 25-35% chữ cái mang dấu. Lớp text hỏng phông hay OCR cũ không dấu ("NgAn hang Nhi nu6c")
    # thì gần 0, nên dưới 12% là chữ rác.
    letters = [c for c in text.lower() if c.isalpha()]
    return sum(c in VN_MARKS for c in letters) / max(1, len(letters))


def form_ratio(text: str) -> float:
    # Biểu mẫu để trống ("Địa chỉ: ..........") phần lớn là dấu chấm.
    return (text.count(".") + 3 * text.count("…")) / max(1, len(text))


def shingles(text: str, win: int = 60, step: int = 30) -> set[str]:
    return {text[i:i + win] for i in range(0, max(1, len(text) - win + 1), step)}


def cmd_passages(args):
    split = json.loads((DOCS / "split-v5.json").read_text(encoding="utf-8"))
    held = set(split["test"]) | set(split["val"])
    meta = {json.loads(l)["docid"]: json.loads(l) for l in (DOCS / "meta.jsonl").read_text(encoding="utf-8").splitlines()}
    test = [d for d in split["test"] if (DOCS / f"pdf/{d}.pdf").exists()]
    test_summ = {norm(meta[d]["summary"]).lower() for d in split["test"] if d in meta}
    test_sh = set()
    for d in test:
        try:
            test_sh |= shingles(doc_text(d))
        except Exception:
            pass
    rng = random.Random(args.seed)
    cands = sorted(p.stem for p in (DOCS / "pdf").glob("*.pdf") if p.stem not in held and p.stem in meta)
    rng.shuffle(cands)
    out, stats = [], {"no_text": 0, "garbled": 0, "same_summary": 0, "overlap_test": 0, "kept_docs": 0}
    for d in cands:
        if len(out) >= args.max:
            break
        if norm(meta[d]["summary"]).lower() in test_summ:
            stats["same_summary"] += 1; continue
        try:
            text = doc_text(d)
        except Exception:
            stats["no_text"] += 1; continue
        if len(text) < 1500 or sum(c.isalpha() for c in text) < 0.6 * len(text.replace(" ", "")):
            stats["no_text"] += 1; continue
        if vn_ratio(text) < 0.12:
            stats["garbled"] += 1; continue
        sh = shingles(text)
        if len(sh & test_sh) >= 0.2 * len(sh):
            stats["overlap_test"] += 1; continue
        chunks = [c for c in chunks_of(text) if len(c) >= 400 and form_ratio(c) <= 0.15 and vn_ratio(c) >= 0.12]
        for k, c in enumerate(rng.sample(chunks, min(args.per_doc, len(chunks)))):
            out.append({"pid": f"{d}-{k}", "docid": d, "summary": meta[d]["summary"], "text": c})
        stats["kept_docs"] += 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    print(len(out), "đoạn", stats)


def ask(url: str, model: str, prompt: str, temperature: float) -> str:
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": temperature,
            "max_tokens": 160}
    req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    for attempt in range(5):
        try:
            return json.load(urllib.request.urlopen(req, timeout=600))["choices"][0]["message"]["content"]
        except Exception:
            if attempt == 4:
                raise
            time.sleep(5)


def clean(raw: str) -> str:
    # Model hay bọc câu hỏi trong ngoặc kép hay thêm "Câu hỏi:"; chỉ giữ dòng đầu có dấu hỏi.
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
    for line in raw.splitlines():
        line = line.strip().strip('"“”*').removeprefix("Câu hỏi:").strip()
        if line.endswith("?"):
            return line
    return ""


def cmd_generate(args):
    rows = [json.loads(l) for l in args.passages.read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit:
        rows = rows[:args.limit]
    done = set()
    if args.out.exists():
        done = {json.loads(l)["pid"] for l in args.out.read_text(encoding="utf-8").splitlines() if l.strip()}
    todo = [r for r in rows if r["pid"] not in done]
    print(len(todo), "đoạn cần sinh câu hỏi", flush=True)
    t = time.time()

    def work(r):
        raw = ask(args.url, args.model, PROMPT.format(summary=r["summary"], text=r["text"]), args.temperature)
        return {"pid": r["pid"], "question": clean(raw), "raw": raw}

    with open(args.out, "a", encoding="utf-8") as f, ThreadPoolExecutor(args.jobs) as pool:
        for n, res in enumerate(pool.map(work, todo), 1):
            f.write(json.dumps(res, ensure_ascii=False) + "\n"); f.flush()
            if n % 50 == 0:
                print(n, "đoạn,", round((time.time() - t) / n, 2), "giây mỗi đoạn", flush=True)


def cmd_view(args):
    ps = {json.loads(l)["pid"]: json.loads(l) for l in args.passages.read_text(encoding="utf-8").splitlines() if l.strip()}
    for line in args.questions.read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        print(f"### {q['pid']}  {ps[q['pid']]['summary'][:100]}\n{ps[q['pid']]['text']}\n>>> {q['question']}\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["passages", "generate", "view"])
    p.add_argument("--out", type=Path)
    p.add_argument("--passages", type=Path)
    p.add_argument("--questions", type=Path)
    p.add_argument("--max", type=int, default=8000, help="passages: số đoạn tối đa")
    p.add_argument("--per-doc", type=int, default=2, help="passages: số đoạn tối đa mỗi văn bản")
    p.add_argument("--seed", type=int, default=36)
    p.add_argument("--url", default="http://127.0.0.1:8080")
    p.add_argument("--model", default="local")
    p.add_argument("--temperature", type=float, default=0.7)
    p.add_argument("--jobs", type=int, default=4, help="generate: số request gửi cùng lúc")
    p.add_argument("--limit", type=int, default=0)
    args = p.parse_args()
    {"passages": cmd_passages, "generate": cmd_generate, "view": cmd_view}[args.cmd](args)


if __name__ == "__main__":
    main()
