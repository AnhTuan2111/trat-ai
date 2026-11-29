"""Hai bản BamiBERT đã fine-tune cho văn bản (issue #6): phân loại loại văn bản và lấy số ký hiệu, ngày ban hành, trích
yếu, người ký. scripts.train_doc train chúng; server/provider.py dùng chúng để trả lời model trat-extract, trat-classify.

Chữ đưa vào là trang đầu và trang cuối của văn bản. Model đọc FIRST_TOKENS token đầu của trang đầu và LAST_TOKENS token
cuối của trang cuối, vì số, ngày, loại, trích yếu ở đầu văn bản còn người ký ở cuối.
"""
import json
import os
import re
import threading
import unicodedata
from pathlib import Path

from trat import ROOT

FIELDS = ["number", "date", "summary", "signer"]
LABELS = ["O"] + [f"{prefix}-{field}" for field in FIELDS for prefix in ("B", "I")]
FIRST_TOKENS, LAST_TOKENS = 896, 384
TYPE_DIR = ROOT / "model" / "doc" / "type"
FIELDS_DIR = ROOT / "model" / "doc" / "fields"


def fold(text: str) -> str:
    """Bỏ dấu, viết thường, giữ nguyên độ dài để vị trí trên chuỗi này dùng được cho chuỗi gốc."""
    out = []
    for char in text:
        base = unicodedata.normalize("NFD", char)[0].lower()
        out.append("d" if base in "đð" else base)
    return "".join(out)


def build_text(first: str, last: str) -> str:
    return first + ("\n\n" + last if last else "")


def encode(tokenizer, first: str, last: str):
    """Mã token kèm offset về chuỗi gốc (chuỗi build_text), đã cắt theo FIRST_TOKENS và LAST_TOKENS."""
    text = build_text(first, last)
    enc = tokenizer(text, return_offsets_mapping=True, add_special_tokens=False)
    cut = len(first)
    head = [i for i, (a, _) in enumerate(enc["offset_mapping"]) if a < cut][:FIRST_TOKENS]
    tail = [i for i, (a, _) in enumerate(enc["offset_mapping"]) if a >= cut][-LAST_TOKENS:]
    keep = head + tail
    ids = [tokenizer.cls_token_id] + [enc["input_ids"][i] for i in keep] + [tokenizer.sep_token_id]
    offsets = [(0, 0)] + [enc["offset_mapping"][i] for i in keep] + [(0, 0)]
    return text, ids, offsets


def extract(probs, offsets, text: str) -> dict[str, tuple[str, float]]:
    """Ghép các token liền nhau cùng trường thành một đoạn, lấy đoạn dài nhất của mỗi trường.
    probs là xác suất từng nhãn của từng token; độ tin cậy của đoạn là trung bình xác suất nhãn đã chọn."""
    best = probs.argmax(-1).tolist()
    found: dict[str, tuple[int, int, list[float]]] = {}
    current, start, end, scores = None, 0, 0, []

    def close():
        if current and (current not in found or end - start > found[current][1] - found[current][0]):
            found[current] = (start, end, scores)

    for k, ((a, b), label) in enumerate(zip(offsets, best)):
        tag = LABELS[label]
        field = tag[2:] if tag != "O" else None
        if field and (tag.startswith("B") or field != current):
            close()
            current, start, end, scores = field, a, b, [float(probs[k, label])]
        elif field and field == current:
            end, scores = b, scores + [float(probs[k, label])]
        else:
            close()
            current = None
    close()
    return {f: (text[a:b].strip(), sum(s) / len(s)) for f, (a, b, s) in found.items() if s}


def to_date(span: str) -> str:
    """"ngày 05 tháng 9 năm 2025" thành "05-09-2025"; không đọc được thì chuỗi rỗng. Chữ "ngày" có thể thiếu, vì model
    đôi khi gắn nhãn đoạn ngày bắt đầu từ con số."""
    m = re.search(r"(?:ngay\s*)?(\d{1,2})\s*thang\s*(\d{1,2})\s*nam\s*(\d{4})", fold(span))
    return f"{int(m[1]):02d}-{int(m[2]):02d}-{m[3]}" if m else ""


class DocModels:
    """Nạp hai model một lần, chạy trên CPU. Thiếu thư mục model thì available() trả False."""

    def __init__(self, type_dir: Path = TYPE_DIR, fields_dir: Path = FIELDS_DIR):
        self.type_dir, self.fields_dir = type_dir, fields_dir
        self.lock = threading.Lock()
        self._loaded = False

    def available(self) -> bool:
        return (self.type_dir / "config.json").exists() and (self.fields_dir / "config.json").exists()

    def _load(self):
        if self._loaded:
            return
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        import torch
        from transformers import AutoModelForSequenceClassification, AutoModelForTokenClassification, AutoTokenizer
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(self.fields_dir)
        self.type_model = AutoModelForSequenceClassification.from_pretrained(self.type_dir).eval()
        self.fields_model = AutoModelForTokenClassification.from_pretrained(self.fields_dir).eval()
        self.classes = json.loads((self.type_dir / "report.json").read_text(encoding="utf-8"))["classes"]
        self._loaded = True

    def _run(self, model, first: str, last: str):
        text, ids, offsets = encode(self.tokenizer, first, last)
        with self.torch.no_grad():
            logits = model(input_ids=self.torch.tensor([ids])).logits[0]
        return text, offsets, logits.float().softmax(-1)

    def doc_type(self, first: str, last: str = "") -> tuple[str, float]:
        with self.lock:
            self._load()
            _, _, probs = self._run(self.type_model, first, last)
        k = int(probs.argmax())
        return self.classes[k], float(probs[k])

    def fields(self, first: str, last: str = "") -> dict[str, tuple[str, float]]:
        with self.lock:
            self._load()
            text, offsets, probs = self._run(self.fields_model, first, last)
        return extract(probs, offsets, text)
