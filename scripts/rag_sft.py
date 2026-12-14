"""Dựng dữ liệu train Gemma 4 E2B trả lời từ đoạn trích theo cách RAFT (issue #43).

    python -m scripts.rag_sft tasks --passages passages.jsonl --questions q_gemma4-31b.jsonl --out out/rag/sft/tasks.jsonl
    python scripts/rag_sft.py generate --passages <tệp> --tasks <tệp> --out <tệp> --url http://127.0.0.1:8080 [--limit 40]
    python -m scripts.rag_sft assemble --passages <tệp> --tasks <tệp> --answers <tệp> --out out/rag/sft
    python -m scripts.rag_sft view --passages <tệp> --tasks <tệp> --answers <tệp> [--n 30]   # in mẫu để đọc tay
    python -m scripts.rag_sft sheets --passages <tệp> --tasks <tệp> --out out/rag/sft/sheets [--size 25]
    python -m scripts.rag_sft collect --tasks <tệp> --labels out/rag/sft/sheets --out out/rag/sft/answers_claude.jsonl

Câu hỏi lấy từ cặp câu hỏi và đoạn văn của scripts/rag_pairs.py (văn bản ngoài tập test và val của split-v5). Lệnh tasks
lọc cặp như scripts/train_rag_embed.py: e5 gốc phải xếp đoạn nguồn trong --keep-top đoạn đầu. Mỗi câu hỏi kèm 3 đoạn
nhiễu, là đoạn của văn bản khác mà e5 xếp gần câu hỏi nhất, bỏ đoạn có từ 20% khúc 60 ký tự trùng đoạn nguồn (bản dự thảo
và bản hợp nhất của cùng một văn bản). Một phần câu hỏi được đánh dấu "premise": model thầy viết lại câu hỏi cho cài một
chi tiết sai, rồi trả lời chỉ ra chi tiết đó.

Lệnh generate chỉ dùng thư viện chuẩn để chạy trên Kaggle cạnh llama-server (scripts/kaggle_rag_gen.py). Model thầy chỉ
đọc đoạn nguồn; số đoạn trong câu trả lời do assemble gắn sau, khi đã xếp thứ tự đoạn. Chạy lại thì bỏ qua câu đã có.

Câu trả lời mẫu có hai nguồn. Lệnh generate nhờ model lớn viết; lệnh sheets in từng tờ 25 câu để người (hay Claude) đọc
đoạn nguồn rồi viết câu trả lời vào tệp <tờ>.ans, mỗi câu một khối "### <pid>" kèm dòng "Q:" (câu hỏi, sửa được) và "A:"
(câu trả lời; "BO" là bỏ câu). Lệnh collect gom các tệp .ans thành cùng khuôn với tệp ra của generate.

Lệnh assemble ghép mẫu chat theo prompt của scripts/bench_rag.py: 3 đoạn xếp ngẫu nhiên gồm đoạn nguồn và 2 đoạn nhiễu.
Tỉ lệ --no-answer số mẫu thay đoạn nguồn bằng đoạn nhiễu thứ ba, câu trả lời là câu từ chối.
"""
import argparse
import json
import random
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

NOT_FOUND = "Không tìm thấy trong văn bản nguồn."
# Chép từ scripts/bench_rag.py, vì lệnh generate chạy trên Kaggle không có numpy để import tệp đó.
SYSTEM = ("Bạn là trợ lý tra cứu văn bản hành chính. Chỉ trả lời dựa trên các đoạn trích được đưa kèm câu hỏi. "
          "Nếu các đoạn trích không có thông tin thì nói là không tìm thấy trong văn bản. Trả lời ngắn gọn bằng tiếng Việt "
          "và ghi số ký hiệu văn bản nguồn nếu có.")

ANSWER = """Đoạn trích dưới đây lấy từ văn bản hành chính "{summary}".

<doan>
{text}
</doan>

Câu hỏi: {question}

Trả lời câu hỏi chỉ dựa vào đoạn trích. Yêu cầu:
- Một tới ba câu, nêu đủ mọi chi tiết câu hỏi cần (con số, ngày, cơ quan, danh sách), giữ chữ của văn bản cho tên riêng,
  số hiệu và con số.
- Câu hỏi có nhiều vế thì trả lời đủ từng vế.
- Không mở đầu bằng "Theo đoạn trích", không giải thích cách tìm, không ghi nguồn.
- Nếu đoạn trích không đủ thông tin để trả lời trọn câu hỏi thì chỉ ghi đúng một chữ: THIEU"""

PREMISE = """Đoạn trích dưới đây lấy từ văn bản hành chính "{summary}".

<doan>
{text}
</doan>

Câu hỏi gốc: {question}

Viết lại câu hỏi gốc sao cho nó cài một chi tiết sai so với đoạn trích (tên người ký, cơ quan, ngày, con số, hay loại văn
bản), như người hỏi nhớ nhầm. Rồi viết câu trả lời: nói rõ chi tiết nào trong câu hỏi chưa đúng, nêu thông tin đúng theo
đoạn trích, và trả lời phần còn lại của câu hỏi nếu đoạn trích có. Câu trả lời một tới ba câu, không ghi nguồn.
Chỉ trả về JSON một dòng: {{"question": "...", "answer": "..."}}"""


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def shingles(text: str, size: int = 60) -> set[str]:
    return {text[i:i + size] for i in range(0, max(1, len(text) - size + 1), 20)}


def cmd_tasks(args):
    import torch
    from transformers import AutoModel, AutoTokenizer

    from scripts.train_rag_embed import embed_all

    passages = read_jsonl(args.passages)
    index = {p["pid"]: i for i, p in enumerate(passages)}
    qs = [q for q in read_jsonl(args.questions) if q["question"] and q["pid"] in index]
    tok = AutoTokenizer.from_pretrained(args.embed)
    model = AutoModel.from_pretrained(args.embed).to(args.device).eval()
    pv = embed_all(model, tok, [p["text"] for p in passages], "passage: ", 320, args.device)
    qv = embed_all(model, tok, [q["question"] for q in qs], "query: ", 64, args.device)
    order = (qv @ pv.T).argsort(dim=1, descending=True).cpu().tolist()
    del model
    torch.cuda.empty_cache()

    docs = sorted({passages[index[q["pid"]]]["docid"] for q in qs})
    rng = random.Random(args.seed)
    rng.shuffle(docs)
    val_docs = set(docs[:max(1, len(docs) // 20)])
    out, dropped = [], 0
    for q, ranks in zip(qs, order):
        src = index[q["pid"]]
        if src not in ranks[:args.keep_top]:
            dropped += 1
            continue
        doc, sh = passages[src]["docid"], shingles(passages[src]["text"])
        noise = []
        for r in ranks:
            if passages[r]["docid"] == doc:
                continue
            other = shingles(passages[r]["text"])
            if len(sh & other) >= 0.2 * min(len(sh), len(other)):
                continue
            noise.append(passages[r]["pid"])
            if len(noise) == 3:
                break
        out.append({"pid": q["pid"], "question": q["question"], "noise": noise,
                    "kind": "premise" if rng.random() < args.premise else "answer",
                    "split": "val" if doc in val_docs else "train"})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in out), encoding="utf-8")
    kinds = {k: sum(t["kind"] == k for t in out) for k in ("answer", "premise")}
    print(f"{len(out)} câu ({kinds}), val {sum(t['split'] == 'val' for t in out)}, bỏ {dropped} câu vì e5 gốc không "
          f"xếp đoạn nguồn trong {args.keep_top} đoạn đầu")


def ask(url: str, prompt: str, temperature: float, max_tokens: int) -> str:
    body = {"model": "local", "messages": [{"role": "user", "content": prompt}], "temperature": temperature,
            "max_tokens": max_tokens}
    req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    for attempt in range(5):
        try:
            return json.load(urllib.request.urlopen(req, timeout=600))["choices"][0]["message"]["content"]
        except Exception:
            if attempt == 4:
                raise
            time.sleep(5)


def parse(task: dict, raw: str) -> dict:
    """Tách câu hỏi và câu trả lời từ lời model thầy; trả "answer" rỗng khi phải bỏ câu."""
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
    if task["kind"] == "answer":
        answer = raw.strip().strip('"“”')
        return {"question": task["question"], "answer": "" if "THIEU" in answer else answer}
    m = re.search(r"\{.*\}", raw, flags=re.S)
    try:
        obj = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        obj = {}
    return {"question": str(obj.get("question", "")).strip(), "answer": str(obj.get("answer", "")).strip()}


def cmd_generate(args):
    passages = {p["pid"]: p for p in read_jsonl(args.passages)}
    tasks = read_jsonl(args.tasks)
    if args.limit:
        tasks = tasks[:args.limit]
    done = {r["pid"] for r in read_jsonl(args.out)} if args.out.exists() else set()
    todo = [t for t in tasks if t["pid"] not in done]
    print(len(todo), "câu cần sinh câu trả lời", flush=True)
    start = time.time()

    def work(t):
        p = passages[t["pid"]]
        tmpl = ANSWER if t["kind"] == "answer" else PREMISE
        raw = ask(args.url, tmpl.format(summary=p["summary"], text=p["text"], question=t["question"]),
                  args.temperature, 400)
        return {"pid": t["pid"], "kind": t["kind"], **parse(t, raw), "raw": raw}

    with open(args.out, "a", encoding="utf-8") as f, ThreadPoolExecutor(args.jobs) as pool:
        for n, res in enumerate(pool.map(work, todo), 1):
            f.write(json.dumps(res, ensure_ascii=False) + "\n")
            f.flush()
            if n % 50 == 0:
                print(n, "câu,", round((time.time() - start) / n, 2), "giây mỗi câu", flush=True)


def context(passages: dict, pids: list[str]) -> str:
    return "\n\n".join(f"[Đoạn {k + 1}, văn bản {passages[p]['docid']}]\n{passages[p]['text']}"
                       for k, p in enumerate(pids))


def build(task: dict, gen: dict, passages: dict, rng: random.Random, no_answer: float) -> dict:
    """Một mẫu chat: 3 đoạn xếp ngẫu nhiên, câu trả lời gắn số đoạn của đoạn nguồn."""
    if gen["kind"] == "answer" and rng.random() < no_answer and len(task["noise"]) >= 3:
        pids, answer = task["noise"][:3], NOT_FOUND
        rng.shuffle(pids)
    else:
        pids = [task["pid"]] + task["noise"][:2]
        rng.shuffle(pids)
        k = pids.index(task["pid"]) + 1
        answer = f"{gen['answer'].rstrip()} [Đoạn {k}, văn bản {passages[task['pid']]['docid']}]"
    user = f"Các đoạn trích:\n\n{context(passages, pids)}\n\nCâu hỏi: {gen['question']}"
    return {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user},
                         {"role": "assistant", "content": answer}],
            "pid": task["pid"], "kind": gen["kind"] if answer != NOT_FOUND else "none"}


def quote(text: str, answer: str) -> str:
    """Câu trong đoạn nguồn trùng nhiều tiếng nhất với câu trả lời mẫu, làm dòng "Trích:" của prompt v2.

    Câu tách theo dấu chấm, chấm phẩy, xuống dòng. Điểm là số tiếng của câu trả lời có trong câu (tiếng có chữ số tính
    gấp ba), trừ nhẹ theo độ dài, để chọn câu ngắn nhất còn chứa thông tin cần.
    """
    words = set(re.findall(r"\w+", answer.lower()))
    best, score = text, -1.0
    for sent in re.split(r"(?<=[.;])\s+|\n+", text):
        sent = sent.strip(" -")
        toks = re.findall(r"\w+", sent.lower())
        if len(toks) < 4:
            continue
        common = words & set(toks)
        # Số, ngày, số ký hiệu là thứ câu trả lời cần nhất, nên tính nặng hơn chữ thường.
        hit = len(common) + 2 * sum(any(c.isdigit() for c in w) for w in common)
        val = hit - 0.02 * len(toks)
        if val > score:
            best, score = sent, val
    return best


def build_v2(task: dict, gen: dict, passages: dict, meta: dict, rng: random.Random, no_answer: float) -> dict:
    """Mẫu chat theo prompt v2 và dòng đầu văn bản của scripts/bench_rag.py: trích câu nguồn rồi trả lời."""
    from scripts.bench_rag import SYSTEM2, doc_header

    if gen["kind"] == "answer" and rng.random() < no_answer and len(task["noise"]) >= 3:
        pids = task["noise"][:3]
        rng.shuffle(pids)
        answer = "Không tìm thấy trong văn bản."
    else:
        pids = [task["pid"]] + task["noise"][:2]
        rng.shuffle(pids)
        src = passages[task["pid"]]
        m = meta[src["docid"]]
        num = m.get("number", "").strip(" .")
        cite = f"{m.get('type', 'Văn bản')} số {num}" if num else f"văn bản {src['docid']}"
        answer = f"Trích: {quote(src['text'], gen['answer'])}\nTrả lời: {gen['answer'].rstrip()} ({cite})"
    ctx = "\n\n".join(f"[Đoạn {k + 1}, văn bản {passages[p]['docid']}: {doc_header(meta[passages[p]['docid']])}]\n"
                       f"{passages[p]['text']}" for k, p in enumerate(pids))
    user = f"Câu hỏi: {gen['question']}\n\nCác đoạn trích:\n\n{ctx}\n\nCâu hỏi: {gen['question']}"
    return {"messages": [{"role": "system", "content": SYSTEM2}, {"role": "user", "content": user},
                         {"role": "assistant", "content": answer}],
            "pid": task["pid"], "kind": gen["kind"] if not answer.startswith("Không tìm") else "none"}


def cmd_assemble(args):
    passages = {p["pid"]: p for p in read_jsonl(args.passages)}
    tasks = {t["pid"]: t for t in read_jsonl(args.tasks)}
    rng = random.Random(args.seed)
    meta = {}
    if args.prompt == "v2":
        meta = {m["docid"]: m for m in read_jsonl(Path("datasets/docs/meta.jsonl"))}
    out = {"train": [], "val": []}
    skipped = 0
    for gen in read_jsonl(args.answers):
        task = tasks.get(gen["pid"])
        if not task or not gen["answer"] or not gen["question"]:
            skipped += 1
            continue
        if args.prompt == "v2":
            out[task["split"]].append(build_v2(task, gen, passages, meta, rng, args.no_answer))
        else:
            out[task["split"]].append(build(task, gen, passages, rng, args.no_answer))
    args.out.mkdir(parents=True, exist_ok=True)
    for split, rows in out.items():
        (args.out / f"{split}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                                 encoding="utf-8")
        kinds = {k: sum(r["kind"] == k for r in rows) for k in ("answer", "premise", "none")}
        print(split, len(rows), kinds)
    print("bỏ", skipped, "câu vì model thầy không trả lời được hay trả sai khuôn")


def cmd_view(args):
    passages = {p["pid"]: p for p in read_jsonl(args.passages)}
    tasks = {t["pid"]: t for t in read_jsonl(args.tasks)}
    gens = read_jsonl(args.answers)
    random.Random(args.seed).shuffle(gens)
    for g in gens[:args.n]:
        print(f"### {g['pid']} [{g['kind']}]\n{passages[g['pid']]['text']}\n"
              f"Hỏi gốc: {tasks[g['pid']]['question']}\nHỏi: {g['question']}\nĐáp: {g['answer'] or '(bỏ) ' + g['raw']}\n")


def cmd_sheets(args):
    passages = {p["pid"]: p for p in read_jsonl(args.passages)}
    tasks = read_jsonl(args.tasks)
    args.out.mkdir(parents=True, exist_ok=True)
    for b in range(0, len(tasks), args.size):
        lines = []
        for t in tasks[b:b + args.size]:
            p = passages[t["pid"]]
            note = "câu cài chi tiết sai" if t["kind"] == "premise" else "trả lời"
            lines.append(f"### {t['pid']} [{note}]\nVăn bản: {p['summary']}\n{p['text']}\nQ gốc: {t['question']}\n")
        (args.out / f"s{b // args.size:03d}.txt").write_text("\n".join(lines), encoding="utf-8")
    print((len(tasks) + args.size - 1) // args.size, "tờ")


def cmd_collect(args):
    tasks = {t["pid"]: t for t in read_jsonl(args.tasks)}
    out, dropped = [], 0
    for f in sorted(args.labels.glob("*.ans")):
        for block in f.read_text(encoding="utf-8").split("### ")[1:]:
            pid = block.split()[0]
            q = re.search(r"^Q: (.+)$", block, re.M)
            a = re.search(r"^A: (.+(?:\n(?!Q: |### ).+)*)", block, re.M)
            answer = a.group(1).strip() if a else ""
            if answer == "BO":
                dropped += 1
                answer = ""
            out.append({"pid": pid, "kind": tasks[pid]["kind"], "question": q.group(1).strip() if q else
                        tasks[pid]["question"], "answer": answer, "raw": "", "source": f.name})
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    print(len(out), "câu, bỏ", dropped)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["tasks", "generate", "assemble", "view", "sheets", "collect"])
    p.add_argument("--passages", type=Path, required=True)
    p.add_argument("--questions", type=Path, help="tasks: câu hỏi của rag_pairs generate")
    p.add_argument("--tasks", type=Path)
    p.add_argument("--answers", type=Path, help="assemble, view: tệp ra của generate hay collect")
    p.add_argument("--labels", type=Path, help="collect: thư mục chứa các tệp .ans")
    p.add_argument("--size", type=int, default=25, help="sheets: số câu mỗi tờ")
    p.add_argument("--out", type=Path)
    p.add_argument("--embed", default="model/embed/intfloat__multilingual-e5-small")
    p.add_argument("--device", default="cuda")
    p.add_argument("--keep-top", type=int, default=20)
    p.add_argument("--premise", type=float, default=0.15, help="tasks: tỉ lệ câu cài chi tiết sai")
    p.add_argument("--no-answer", type=float, default=0.2, help="assemble: tỉ lệ mẫu không có đoạn nguồn")
    p.add_argument("--prompt", choices=["v1", "v2"], default="v1",
                   help="assemble: v2 theo prompt v2 và dòng đầu văn bản của bench_rag (dòng Trích rồi dòng Trả lời)")
    p.add_argument("--url", default="http://127.0.0.1:8080")
    p.add_argument("--temperature", type=float, default=0.3)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--n", type=int, default=30)
    p.add_argument("--seed", type=int, default=43)
    args = p.parse_args()
    {"tasks": cmd_tasks, "generate": cmd_generate, "assemble": cmd_assemble, "view": cmd_view, "sheets": cmd_sheets,
     "collect": cmd_collect}[args.cmd](args)


if __name__ == "__main__":
    main()
