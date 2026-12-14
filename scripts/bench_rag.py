"""Chấm chatbot hỏi đáp (RAG) trên golden set: e5 tìm đoạn, language model trả lời qua llama-server (issue #35).

    python -m scripts.bench_rag check                       # mọi câu trích của golden set có nguyên văn trong văn bản
    python -m scripts.bench_rag index                       # chia văn bản test thành đoạn, tính vector, ghi vào --work
    python -m scripts.bench_rag retrieve                    # recall@3, recall@5 theo loại câu hỏi
    python -m scripts.bench_rag retrieve --bm25 --tag _bm25 # ghép thêm tìm theo từ khoá, ghi retrieve_bm25.json
    python -m scripts.bench_rag answer --llama <llama-server.exe> -- <option của llama-server>
    python -m scripts.bench_rag score --grades <tệp điểm>   # tổng điểm của một tệp chấm tay

Kho tìm kiếm là mọi văn bản test của datasets/docs/split-v5.json có PDF và lớp text (151 văn bản). Chữ lấy bằng pypdfium2,
đưa về NFC và gộp khoảng trắng, vì vài PDF trộn dấu dựng sẵn với dấu tổ hợp và xuống dòng giữa câu. Đoạn dài 900 ký tự,
bước 700.

Lệnh answer cho model trả lời mỗi câu hai lượt: "rag" với --k đoạn tìm được (mặc định 3), "oracle" với đoạn chứa câu trích (tối đa 3),
để tách lỗi tìm đoạn với lỗi đọc. Script không tự chấm: người đọc từng câu trả lời rồi ghi điểm vào tệp, mỗi dòng
"<id> <điểm rag> <điểm oracle>", thang CRAG: 1 đúng, 0.5 đúng một phần, 0 "không tìm thấy", -1 sai hoặc bịa.
"""
import argparse
import json
import re
import subprocess
import sys
import time
import unicodedata
import urllib.request
from collections import defaultdict
from pathlib import Path

import numpy as np

DOCS = Path("datasets/docs")
GOLD = Path("experiments/rag_gold_v1.jsonl")
EMBED = Path("model/embed/intfloat__multilingual-e5-small")
URL = "http://127.0.0.1:8099"
SYSTEM = ("Bạn là trợ lý tra cứu văn bản hành chính. Chỉ trả lời dựa trên các đoạn trích được đưa kèm câu hỏi. "
          "Nếu các đoạn trích không có thông tin thì nói là không tìm thấy trong văn bản. Trả lời ngắn gọn bằng tiếng Việt "
          "và ghi số ký hiệu văn bản nguồn nếu có.")
# Prompt v2 (issue #43): đọc 40 câu Gemma 4 E2B trả sai dù được đưa đoạn có đáp án thì 26 câu là "không tìm thấy" khi đáp
# án nằm nguyên văn trong đoạn, và câu có tiền đề sai thì Gemma trả lời luôn mà không chỉ ra chỗ sai. Bản này bắt model
# trích câu liên quan trước, chỉ từ chối khi không đoạn nào nói tới điều được hỏi, và kiểm tra tiền đề.
SYSTEM2 = ("Bạn là trợ lý tra cứu văn bản hành chính. Mỗi đoạn trích mở đầu bằng dòng ghi văn bản chứa nó (loại, số ký hiệu, "
           "ngày, cơ quan ban hành, người ký, trích yếu); đoạn trích là một phần của văn bản đó, nên điều đoạn trích quy định "
           "là điều văn bản đó quy định.\n"
           "Cách trả lời:\n"
           "1. Tìm trong các đoạn trích câu nói về điều được hỏi. Câu hỏi có thể dùng chữ khác với văn bản, gọi văn bản bằng "
           "số ký hiệu, ngày hay trích yếu.\n"
           "2. Viết dòng \"Trích:\" chép nguyên văn câu ngắn nhất chứa thông tin cần, rồi dòng \"Trả lời:\" trả lời ngắn gọn "
           "bằng tiếng Việt, kèm số ký hiệu văn bản nguồn.\n"
           "3. Nếu câu hỏi giả định một điều mà văn bản nói khác (sai người, sai ngày, sai số, sai cơ quan), câu trả lời phải "
           "nói rõ điều đó không đúng rồi nêu điều văn bản ghi.\n"
           "4. Câu hỏi so sánh hai văn bản thì tìm thông tin của từng văn bản rồi mới so.\n"
           "Chỉ khi không đoạn nào nói tới điều được hỏi thì chỉ trả lời một câu: Không tìm thấy trong văn bản.")


def doc_header(meta: dict) -> str:
    # Đoạn cắt giữa văn bản không còn tên văn bản, nên câu hỏi gọi văn bản bằng số hay ngày thì model không nối được.
    # Trong sản phẩm, các trường này lấy từ bước trích trường của Trát; ở golden set lấy từ datasets/docs/meta.jsonl.
    num = meta.get("number", "").strip(" .")
    head = f"{meta.get('type', 'Văn bản')}{' số ' + num if num else ''}"
    if meta.get("date"):
        head += " ngày " + meta["date"].replace("-", "/")
    if meta.get("issuer"):
        head += " của " + meta["issuer"]
    if meta.get("signer"):
        head += ", người ký " + meta["signer"]
    if meta.get("summary"):
        head += ". Trích yếu: " + meta["summary"]
    return head


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip()


def chunks_of(text: str, size: int = 900, step: int = 700) -> list[str]:
    # Hai đoạn liền nhau chồng 200 ký tự, để câu nằm vắt qua chỗ cắt vẫn còn nguyên ở một đoạn.
    return [text[i:i + size] for i in range(0, max(1, len(text) - size + step), step)]


def doc_text(docid: str) -> str:
    import pypdfium2
    pdf = pypdfium2.PdfDocument(str(DOCS / f"pdf/{docid}.pdf"))
    return norm("\n".join(p.get_textpage().get_text_range() for p in pdf))


def test_docs() -> list[str]:
    test = set(json.loads((DOCS / "split-v5.json").read_text(encoding="utf-8"))["test"])
    return [d for d in sorted(test) if (DOCS / f"pdf/{d}.pdf").exists() and (DOCS / f"text/{d}.json").exists()]


def questions(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_embed(folder: Path):
    import torch
    from transformers import AutoModel, AutoTokenizer
    torch.set_num_threads(6)
    tok = AutoTokenizer.from_pretrained(folder)
    model = AutoModel.from_pretrained(folder).eval()

    def embed(texts: list[str], prefix: str) -> np.ndarray:
        # e5 được train với tiền tố "query: " cho câu hỏi và "passage: " cho đoạn văn; vector là trung bình các token.
        out = []
        for i in range(0, len(texts), 32):
            enc = tok([prefix + t for t in texts[i:i + 32]], padding=True, truncation=True, max_length=512,
                      return_tensors="pt")
            with torch.inference_mode():
                h = model(**enc).last_hidden_state
            v = (h * enc["attention_mask"][..., None]).sum(1) / enc["attention_mask"].sum(1, keepdim=True)
            out.append(torch.nn.functional.normalize(v, dim=-1).numpy())
        return np.concatenate(out)
    return embed


def covers(chunk: str, quote: str, win: int = 60) -> bool:
    # Câu trích có thể vắt qua ranh giới hai đoạn, nên một khúc 60 ký tự liên tiếp của nó có trong đoạn là đủ.
    q = norm(quote)
    if len(q) <= win:
        return q in chunk
    return any(q[i:i + win] in chunk for i in range(0, len(q) - win + 1, 10))


def hit(q: dict, rows: list[dict]) -> bool:
    # Câu so sánh cần mọi văn bản nguồn, mỗi văn bản ít nhất một câu trích; loại khác chỉ cần một câu trích.
    found = {e["docid"]: False for e in q["evidence"]}
    for e in q["evidence"]:
        if any(r["docid"] == e["docid"] and covers(r["text"], e["quote"]) for r in rows):
            found[e["docid"]] = True
    return all(found.values()) if q["type"] == "compare" else any(found.values())


def cmd_check(args):
    bad, texts = 0, {}
    for q in questions(args.gold):
        if q["answerable"] and not q["evidence"]:
            print(q["id"], "thiếu câu trích"); bad += 1
        for e in q["evidence"]:
            if e["docid"] not in texts:
                texts[e["docid"]] = doc_text(e["docid"])
            if norm(e["quote"]) not in texts[e["docid"]]:
                print(q["id"], e["docid"], "không khớp:", e["quote"][:80]); bad += 1
    print("lỗi:", bad)
    sys.exit(1 if bad else 0)


def cmd_index(args):
    ids = test_docs()
    rows = [{"docid": d, "text": c} for d in ids for c in chunks_of(doc_text(d))]
    t = time.time()
    vec = load_embed(args.embed)([r["text"] for r in rows], "passage: ")
    args.work.mkdir(parents=True, exist_ok=True)
    np.savez(args.work / "index.npz", vec=vec)
    (args.work / "chunks.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(len(ids), "văn bản,", len(rows), "đoạn, tính vector", round(time.time() - t), "giây")


def tokens(text: str) -> list[str]:
    # Tiếng Việt viết rời từng âm tiết, nên thêm cặp âm tiết liền nhau để "quyết định" khác "định quyết".
    # Số hiệu như "52/2026/NĐ-CP" giữ thêm thành một token nguyên khối để câu hỏi nêu số hiệu khớp chặt.
    t = text.lower()
    words = re.findall(r"\w+", t)
    return words + [a + " " + b for a, b in zip(words, words[1:])] + re.findall(r"\w+(?:/[\w.-]+)+", t)


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75):
        self.post, self.k1, self.b = defaultdict(list), k1, b
        self.len = np.array([0] * len(docs), dtype=float)
        for i, d in enumerate(docs):
            tf = defaultdict(int)
            for w in tokens(d):
                tf[w] += 1
            self.len[i] = sum(tf.values())
            for w, c in tf.items():
                self.post[w].append((i, c))
        self.avg = self.len.mean()

    def scores(self, query: str) -> np.ndarray:
        out, n = np.zeros(len(self.len)), len(self.len)
        for w in set(tokens(query)):
            p = self.post.get(w)
            if not p:
                continue
            idf = np.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5))
            ids = np.array([i for i, _ in p]); tf = np.array([c for _, c in p], dtype=float)
            out[ids] += idf * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.len[ids] / self.avg))
        return out


def rank(dense: np.ndarray, sparse: np.ndarray | None, rows: list[dict], per_doc: int, k: int = 10) -> list[int]:
    # Ghép hai bảng xếp hạng bằng reciprocal rank fusion: mỗi đoạn được 1/(60 + hạng) ở từng bảng.
    order = np.argsort(-dense)
    if sparse is not None:
        fused = np.zeros(len(dense))
        fused[order[:200]] += 1 / (60 + np.arange(1, 201))
        fused[np.argsort(-sparse)[:200]] += 1 / (60 + np.arange(1, 201))
        order = np.argsort(-fused)
    picked, count = [], defaultdict(int)
    for i in order:
        d = rows[i]["docid"]
        if per_doc and count[d] >= per_doc:
            continue
        picked.append(int(i)); count[d] += 1
        if len(picked) == k:
            break
    return picked


def cmd_retrieve(args):
    rows = json.loads((args.work / "chunks.json").read_text(encoding="utf-8"))
    vec = np.load(args.work / "index.npz")["vec"]
    qs = questions(args.gold)
    qv = load_embed(args.embed)([q["question"] for q in qs], "query: ")
    bm = BM25([r["text"] for r in rows]) if args.bm25 else None
    out, by_type = [], defaultdict(lambda: [0, 0, 0])
    for q, v in zip(qs, qv):
        top = rank(vec @ v, bm.scores(q["question"]) if bm else None, rows, args.per_doc)
        r = {"id": q["id"], "top": top}
        if q["answerable"]:
            r["hit3"], r["hit5"] = hit(q, [rows[i] for i in top[:3]]), hit(q, [rows[i] for i in top[:5]])
            s = by_type[q["type"]]
            s[0] += 1; s[1] += r["hit3"]; s[2] += r["hit5"]
        out.append(r)
    (args.work / f"retrieve{args.tag}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    n, h3, h5 = (sum(s[k] for s in by_type.values()) for k in range(3))
    print(f"{n} câu có đáp án: recall@3 {h3 / n:.0%}, recall@5 {h5 / n:.0%}")
    for t, (c, a, b) in sorted(by_type.items()):
        print(f"  {t:13s} {c:3d} câu  recall@3 {a / c:.0%}  recall@5 {b / c:.0%}")


def oracle_rows(q: dict, rows: list[dict], top: list[int]) -> list[int]:
    # Mỗi câu trích lấy một đoạn chứa nó, ưu tiên đoạn chứa trọn câu; câu không có đáp án thì dùng 3 đoạn tìm được.
    if not q["evidence"]:
        return top[:3]
    picked = []
    for e in q["evidence"]:
        cands = [i for i, r in enumerate(rows) if r["docid"] == e["docid"] and covers(r["text"], e["quote"])]
        full = [i for i in cands if norm(e["quote"]) in rows[i]["text"]]
        i = (full or cands or [None])[0]
        if i is not None and i not in picked:
            picked.append(i)
    return picked[:3]


def ask(messages: list[dict], max_tokens: int = 512) -> tuple[str, float]:
    body = {"messages": messages, "temperature": 0, "max_tokens": max_tokens}
    req = urllib.request.Request(URL + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    t = time.time()
    r = json.load(urllib.request.urlopen(req, timeout=600))
    return r["choices"][0]["message"]["content"], round(time.time() - t, 2)


def cmd_answer(args):
    rows = json.loads((args.work / "chunks.json").read_text(encoding="utf-8"))
    meta = {}
    if args.header:
        for line in (DOCS / "meta.jsonl").read_text(encoding="utf-8").splitlines():
            m = json.loads(line)
            meta[m["docid"]] = m
    system = SYSTEM2 if args.prompt == "v2" else SYSTEM

    def label(k: int, i: int) -> str:
        d = rows[i]["docid"]
        if d in meta:
            return f"[Đoạn {k + 1}, văn bản {d}: {doc_header(meta[d])}]"
        return f"[Đoạn {k + 1}, văn bản {d}]"

    ret = {r["id"]: r for r in json.loads((args.work / f"retrieve{args.tag}.json").read_text(encoding="utf-8"))}
    proc = subprocess.Popen([str(args.llama), "--port", "8099", "--reasoning", "off", *args.server],
                            stdout=subprocess.DEVNULL, stderr=open(args.work / "llama-server.log", "w"))
    try:
        while True:
            try:
                urllib.request.urlopen(URL + "/health", timeout=2)
                break
            except Exception:
                if proc.poll() is not None:
                    sys.exit("llama-server thoát, xem llama-server.log")
                time.sleep(1)
        # Ghi tệp sau mỗi câu và bỏ qua câu đã có, vì máy chấm (studio Lightning) bị cắt phiên sau 4 giờ.
        out = json.loads(args.out.read_text(encoding="utf-8")) if args.out.exists() else []
        done = {r["id"] for r in out}
        part, parts = map(int, args.part.split("/"))
        for n, q in enumerate(questions(args.gold)):
            if q["id"] in done or n % parts != part:
                continue
            res = {"id": q["id"]}
            for mode in args.modes.split(","):
                top = ret[q["id"]]["top"][:args.k] if mode == "rag" else oracle_rows(q, rows, ret[q["id"]]["top"])
                ctx = "\n\n".join(f"{label(k, i)}\n{rows[i]['text']}" for k, i in enumerate(top))
                user = f"Các đoạn trích:\n\n{ctx}\n\nCâu hỏi: {q['question']}"
                if args.prompt == "v2":
                    # Nhắc câu hỏi trước các đoạn, để model đọc đoạn khi đã biết cần tìm gì.
                    user = f"Câu hỏi: {q['question']}\n\n" + user
                text, sec = ask([{"role": "system", "content": system}, {"role": "user", "content": user}],
                                args.max_tokens)
                res[mode] = {"chunks": top, "answer": text, "sec": sec}
            out.append(res)
            args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            print(q["id"], *(res[m]["sec"] for m in args.modes.split(",")), flush=True)
    finally:
        proc.terminate()


def cmd_score(args):
    grades = {}
    for line in args.grades.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            qid, rag, oracle = line.split()
            grades[qid] = (float(rag), float(oracle))
    qs = questions(args.gold)
    missing = [q["id"] for q in qs if q["id"] not in grades]
    if missing:
        sys.exit(f"thiếu điểm: {missing}")

    def summary(ids: list[str], k: int) -> dict:
        v = [grades[i][k] for i in ids]
        return {"n": len(v), "mean": round(sum(v) / len(v), 3), "right": v.count(1), "partial": v.count(0.5),
                "none": v.count(0), "wrong": v.count(-1)}
    ids = [q["id"] for q in qs]
    report = {"all": {"rag": summary(ids, 0), "oracle": summary(ids, 1)}, "by_type": {}}
    by_type = defaultdict(list)
    for q in qs:
        by_type[q["type"]].append(q["id"])
    for t, l in sorted(by_type.items()):
        report["by_type"][t] = {"rag": summary(l, 0), "oracle": summary(l, 1)}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["check", "index", "retrieve", "answer", "score"])
    p.add_argument("--gold", type=Path, default=GOLD)
    p.add_argument("--embed", type=Path, default=EMBED, help="thư mục model e5")
    p.add_argument("--work", type=Path, default=Path("out/rag/e5-small"), help="nơi ghi index và kết quả tìm đoạn")
    p.add_argument("--llama", type=Path, help="đường dẫn llama-server")
    p.add_argument("--out", type=Path, help="answer: tệp câu trả lời; score: tệp tổng điểm")
    p.add_argument("--grades", type=Path, help="tệp điểm chấm tay")
    p.add_argument("--bm25", action="store_true", help="retrieve: ghép thêm tìm theo từ khoá (BM25)")
    p.add_argument("--per-doc", type=int, default=0, help="retrieve: mỗi văn bản lấy tối đa bấy nhiêu đoạn, 0 là không giới hạn")
    p.add_argument("--tag", default="", help="hậu tố tên tệp retrieve<tag>.json, để giữ nhiều cách tìm trong cùng --work")
    p.add_argument("--k", type=int, default=3, help="answer: số đoạn đưa cho model ở lượt rag")
    p.add_argument("--modes", default="rag,oracle", help="answer: các lượt cần chạy")
    p.add_argument("--prompt", choices=["v1", "v2"], default="v1", help="answer: v2 trích trước rồi trả lời, bớt từ chối")
    p.add_argument("--part", default="0/1", help="answer: i/n chỉ trả lời câu thứ i, i+n, i+2n..., để chia cho nhiều máy")
    p.add_argument("--max-tokens", type=int, default=512,
                   help="answer: giới hạn token trả lời; prompt v2 viết dòng Trích trước nên cần nhiều hơn")
    p.add_argument("--header", action="store_true", help="answer: ghi loại, số, ngày, cơ quan, người ký, trích yếu ở đầu mỗi đoạn")
    argv = sys.argv[1:]
    server = argv[argv.index("--") + 1:] if "--" in argv else []
    args = p.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    args.server = server
    {"check": cmd_check, "index": cmd_index, "retrieve": cmd_retrieve, "answer": cmd_answer, "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    main()
