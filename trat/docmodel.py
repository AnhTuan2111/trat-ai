"""Hai bản BamiBERT đã fine-tune cho văn bản (issue #6): phân loại loại văn bản và lấy số ký hiệu, ngày ban hành, trích
yếu, người ký. scripts.train_doc train chúng; server/provider.py dùng chúng để trả lời model trat-extract, trat-classify.

Chữ đưa vào là trang đầu và trang ký của văn bản (signing_page). Model đọc FIRST_TOKENS token đầu của trang đầu và
LAST_TOKENS token cuối của trang ký, vì số, ngày, loại, trích yếu ở đầu văn bản còn người ký ở khối ký.
"""
import importlib.util
import json
import os
import re
import threading
import unicodedata
from pathlib import Path

from trat import ROOT
from trat.threads import cpu_threads

FIELDS = ["number", "date", "summary", "signer"]
LABELS = ["O"] + [f"{prefix}-{field}" for field in FIELDS for prefix in ("B", "I")]
FIRST_TOKENS, LAST_TOKENS = 896, 384
# chỗ để model khi máy chủ chưa có model/releases.json (server/releases.py), như lúc chạy ở máy cá nhân
TYPE_DIR = ROOT / "model" / "doc" / "type"
ABSTRACT_DIR = ROOT / "model" / "doc" / "type-abstract"
FIELDS_DIR = ROOT / "model" / "doc" / "fields"


def fold(text: str) -> str:
    """Bỏ dấu, viết thường, giữ nguyên độ dài để vị trí trên chuỗi này dùng được cho chuỗi gốc."""
    out = []
    for char in text:
        base = unicodedata.normalize("NFD", char)[0].lower()
        out.append("d" if base in "đð" else base)
    return "".join(out)


# Khối ký (người ký, "Nơi nhận") không phải lúc nào cũng ở trang cuối: văn bản có phụ lục ký ở trang giữa, còn văn bản
# hợp nhất ghi số, ngày, người ký trong khối "XÁC THỰC VĂN BẢN HỢP NHẤT". Đo trên tập test lớp text của datasets/docs
# (140 văn bản có tên người ký trong lớp text): trang cuối chứa người ký ở 107 văn bản, trang chọn theo hai mẫu dưới ở 134.
CONSOLIDATED = re.compile(r"xac\s+thuc\s+van\s+ban\s+hop\s+nhat")
RECIPIENTS = re.compile(r"\bnoi\s+nhan\b")


def signing_page(pages: list[str]) -> int:
    """Trang có khối ký, tính từ trang thứ hai: trang có khối xác thực văn bản hợp nhất, không có thì trang đầu tiên có
    "Nơi nhận", không có nữa thì trang cuối."""
    for pattern in (CONSOLIDATED, RECIPIENTS):
        for index in range(1, len(pages)):
            if pattern.search(fold(pages[index])):
                return index
    return len(pages) - 1


def signing_part(text: str, skip: int = 1500, before: int = 1200, after: int = 800) -> str:
    """Như signing_page nhưng cho chữ cả văn bản liền một chuỗi, không biết chỗ ngắt trang: lấy đoạn quanh khối ký đầu
    tiên sau skip ký tự đầu (trang đầu), không thấy khối ký thì lấy 1500 ký tự cuối."""
    folded = fold(text)
    for pattern in (CONSOLIDATED, RECIPIENTS):
        match = pattern.search(folded, skip)
        if match:
            return text[max(skip, match.start() - before):match.start() + after]
    return text[-1500:]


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


def _in_word(offsets, text: str, k: int) -> bool:
    """Token k là mảnh nối tiếp của cùng một chữ với token k-1: hai token sát nhau, chữ cái hay chữ số dính liền."""
    a, before = offsets[k][0], offsets[k - 1][1]
    return 0 < a == before < len(text) and text[a].isalnum() and text[a - 1].isalnum()


def _whole_words(tags: list[int], offsets, text: str) -> list[int]:
    """Mảnh O dính trong một chữ với mảnh có trường thì nhận trường đó. Tokenizer cắt "III/2026" thành "/202" và "6";
    model đôi khi gắn O cho mảnh cuối (issue #12: trích yếu mất chữ số cuối), mà một chữ không thể nửa trong nửa ngoài."""
    tags = list(tags)
    for k in range(1, len(tags)):
        if tags[k] == 0 and tags[k - 1] != 0 and _in_word(offsets, text, k):
            tags[k] = LABELS.index("I-" + LABELS[tags[k - 1]][2:])
    for k in range(len(tags) - 1, 0, -1):
        if tags[k - 1] == 0 and tags[k] != 0 and _in_word(offsets, text, k):
            field = LABELS[tags[k]][2:]
            if LABELS[tags[k]].startswith("B"):
                tags[k - 1], tags[k] = LABELS.index("B-" + field), LABELS.index("I-" + field)
            else:
                tags[k - 1] = LABELS.index("I-" + field)
    return tags


def _viterbi(probs) -> list[int]:
    """Dãy nhãn có tổng log xác suất lớn nhất mà vẫn hợp luật BIO: I-x chỉ đứng sau B-x hay I-x.
    Chọn nhãn từng token một (argmax) thì một token O lẫn giữa cắt trích yếu làm hai, hay tên người ký mở bằng I- vì
    chữ đầu có O 0.55 hơn B 0.40 (issue #12: "Văn A" thay cho "Nguyễn Văn A"); dãy hợp luật nối lại được hai chỗ đó."""
    import numpy as np
    logp = np.log(np.clip(np.asarray(probs, dtype=np.float64), 1e-12, 1.0))
    inside = np.array([tag.startswith("I-") for tag in LABELS])
    allowed = np.array([[not cur.startswith("I-") or (prev != "O" and prev[2:] == cur[2:]) for cur in LABELS]
                        for prev in LABELS])
    trans = np.where(allowed, 0.0, -1e9)
    score = logp[0] + np.where(inside, -1e9, 0.0)
    back = np.zeros(logp.shape, dtype=int)
    for k in range(1, len(logp)):
        total = score[:, None] + trans
        back[k] = total.argmax(0)
        score = total.max(0) + logp[k]
    path = [int(score.argmax())]
    for k in range(len(logp) - 1, 0, -1):
        path.append(int(back[k, path[-1]]))
    return path[::-1]


def _spans(tags: list[int], probs, offsets, text: str) -> dict[str, tuple[str, float]]:
    """Ghép các token liền nhau cùng trường thành một đoạn, lấy đoạn dài nhất của mỗi trường. Độ tin cậy của đoạn là
    trung bình xác suất token thuộc trường đó (B cộng I), vì phân vân giữa B và I không phải phân vân token có thuộc
    trường hay không."""
    found: dict[str, tuple[int, int, list[float]]] = {}
    current, start, end, scores = None, 0, 0, []

    def close():
        if current and (current not in found or end - start > found[current][1] - found[current][0]):
            found[current] = (start, end, scores)

    for k, ((a, b), label) in enumerate(zip(offsets, tags)):
        tag = LABELS[label]
        field = tag[2:] if tag != "O" else None
        if field:
            score = float(probs[k, LABELS.index("B-" + field)] + probs[k, LABELS.index("I-" + field)])
        if field and (tag.startswith("B") or field != current):
            close()
            current, start, end, scores = field, a, b, [score]
        elif field and field == current:
            end, scores = b, scores + [score]
        else:
            close()
            current = None
    close()
    return {f: (text[a:b].strip(), sum(s) / len(s)) for f, (a, b, s) in found.items() if s}


def extract(probs, offsets, text: str) -> dict[str, tuple[str, float]]:
    """Lấy đoạn của từng trường; probs là xác suất từng nhãn của từng token.
    Số ký hiệu và ngày đọc theo argmax từng token, trích yếu và người ký đọc theo dãy nhãn hợp luật BIO (_viterbi).
    Đo trên tập test datasets/docs (split-v5; lớp text, OCR và chữ theo cách hệ thống quản lý văn bản gửi), dãy hợp luật
    lấy lại được 4 trích yếu OCR bị cắt mất phần đầu. Với số ký hiệu và ngày thì nó lại kéo rác OCR vào đầu đoạn
    ("| /VBHN -BNNMT", "ngày 80 tháng 6"), làm hỏng 2 số và 1 ngày, nên hai trường đó giữ cách cũ. Trên chữ OCR, dãy hợp
    luật có khi bỏ hẳn một mảnh tên người ký đứng riêng; khi đó vẫn trả đoạn argmax, vì luật tìm chức vụ người ký
    (trat.heading) cần tên đó để dò dòng chức vụ."""
    by_token = _spans(_whole_words(probs.argmax(-1).tolist(), offsets, text), probs, offsets, text)
    by_path = _spans(_whole_words(_viterbi(probs), offsets, text), probs, offsets, text)
    out = dict(by_token)
    out.update({f: v for f, v in by_path.items() if f in ("summary", "signer")})
    return out


def to_date(span: str) -> str:
    """"ngày 05 tháng 9 năm 2025" thành "05-09-2025"; không đọc được thì chuỗi rỗng. Chữ "ngày" có thể thiếu, vì model
    đôi khi gắn nhãn đoạn ngày bắt đầu từ con số."""
    # OCR hay chèn chấm dẫn của ô viết tay ("tháng ..6") và đọc "năm" thành "ăn": vẫn nhận, nhưng ngày, tháng vô lý thì bỏ
    m = re.search(r"(?:ngay\s*)?[.…\s]*(\d{1,2})[.…\s]*thang[.…\s]*(\d{1,2})[.…\s]*n?am[.…\s]*(\d{4})", fold(span))
    if not m or not (1 <= int(m[1]) <= 31 and 1 <= int(m[2]) <= 12):
        return ""
    return f"{int(m[1]):02d}-{int(m[2]):02d}-{m[3]}"


def onnx_session(folder: Path):
    """Phiên ONNX Runtime của bản model có tệp model.onnx (scripts.export_onnx); None thì chạy bằng torch.

    CPU của cụm không có AVX2, torch khi ấy chạy đường chậm: một model đọc 1.280 token mất 3,0 giây, ONNX Runtime 1,5 giây trên cùng
    12 nhân, logits lệch chưa tới 0,0001 (24/12/2026). TRAT_ONNX=0 để tắt."""
    file = folder / "model.onnx"
    if os.environ.get("TRAT_ONNX", "1") == "0" or not file.exists() or importlib.util.find_spec("onnxruntime") is None:
        return None
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = cpu_threads()
    return onnxruntime.InferenceSession(str(file), options, providers=["CPUExecutionProvider"])


class DocModels:
    """Nạp model theo thư mục và giữ trong bộ nhớ, chạy trên CPU. Mỗi loại (phân loại, trích thông tin) chỉ giữ một bản:
    gọi với thư mục khác (phát hành bản mới) thì bản cũ được bỏ để khỏi tốn RAM."""

    def __init__(self):
        self.lock = threading.Lock()
        self._models: dict[str, tuple[Path, object, object]] = {}

    @staticmethod
    def available(*folders: Path | None) -> bool:
        return all(folder is not None and (folder / "config.json").exists() for folder in folders)

    def _get(self, kind: str, folder: Path):
        cached = self._models.get(kind)
        if cached and cached[0] == folder:
            return cached[1], cached[2]
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        import torch
        from transformers import AutoModelForSequenceClassification, AutoModelForTokenClassification, AutoTokenizer
        self.torch = torch
        self._models.pop(kind, None)
        session = onnx_session(folder)
        if session:
            def model(ids):
                return torch.from_numpy(session.run(None, {"ids": ids.numpy()})[0])
        else:
            loader = AutoModelForTokenClassification if kind == "fields" else AutoModelForSequenceClassification
            network = loader.from_pretrained(folder).eval()

            def model(ids):
                return network(input_ids=ids).logits
        tokenizer = AutoTokenizer.from_pretrained(folder)
        self._models[kind] = (folder, model, tokenizer)
        return model, tokenizer

    def _run(self, model, tokenizer, first: str, last: str):
        text, ids, offsets = encode(tokenizer, first, last)
        with self.torch.no_grad():
            logits = model(self.torch.tensor([ids]))[0]
        return text, offsets, logits.float().softmax(-1)

    def doc_type(self, folder: Path, first: str, last: str = "", kind: str = "type") -> tuple[str, float]:
        """kind "abstract" là model chỉ đọc trích yếu (issue #11), giữ riêng để không đẩy model đọc cả văn bản ra khỏi bộ nhớ."""
        with self.lock:
            model, tokenizer = self._get(kind, folder)
            _, _, probs = self._run(model, tokenizer, first, last)
        classes = json.loads((folder / "report.json").read_text(encoding="utf-8"))["classes"]
        k = int(probs.argmax())
        return classes[k], float(probs[k])

    def fields(self, folder: Path, first: str, last: str = "") -> dict[str, tuple[str, float]]:
        with self.lock:
            model, tokenizer = self._get("fields", folder)
            text, offsets, probs = self._run(model, tokenizer, first, last)
        return extract(probs, offsets, text)
