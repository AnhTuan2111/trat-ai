"""Chấm độ liên quan giữa văn bản đang xem và từng văn bản ứng viên cho tác vụ văn bản liên quan (issue #62).

Hệ thống quản lý văn bản tự tìm văn bản được nhắc số ký hiệu; phần còn lại nó gửi tối đa 12 ứng viên có trích yếu giống
nhất theo trigram, và Trát phải chọn ứng viên cùng vụ việc, cùng chủ đề cụ thể. Model là cross-encoder
BAAI/bge-reranker-v2-m3 đã fine-tune (scripts.train_related): mỗi cặp "trích yếu (cơ quan)" của hai văn bản đi chung một
lượt qua model, ra một điểm 0-1. Cross-encoder đọc hai văn bản cùng lúc nên tách được "cùng chữ" với "cùng việc", còn
embedding mã hoá từng văn bản riêng rồi mới so.

Bảng từ vựng của model đã cắt còn các token chữ Latin và token gặp trong văn bản tiếng Việt (scripts.train_related), để
model nạp vào RAM nhẹ hơn khoảng 600 MB: tokenizer giữ nguyên bản gốc, id của nó đổi sang id mới qua remap.npy, token
ngoài danh sách thành <unk>. Weights lưu fp16 cho nhẹ ổ đĩa, nạp lên chạy fp32 trên CPU.
server/provider.py dùng lớp RelatedModel; scripts.bench_related, scripts.train_related dùng để chấm.
"""
import json
import os
import re
import threading
from pathlib import Path

from trat import ROOT
from trat.threads import Pool, cpu_threads

# chỗ để model khi máy chủ chưa có model/releases.json, như lúc chạy ở máy cá nhân
RELATED_DIR = ROOT / "model" / "related" / "related-bge-m3"
MAX_LENGTH = 192
MAX_ITEMS = 5
# chữ đứng trước số ký hiệu của ứng viên trong văn bản đang xem, theo thứ tự xét; giống luật bước tham chiếu số ký hiệu
# của hệ thống quản lý văn bản, thêm "căn cứ"
LINK_WORDS = (("REPLY", ("trả lời", "phúc đáp")), ("REPLACE", ("thay thế",)), ("AMEND", ("sửa đổi", "bổ sung")),
              ("BASIS", ("căn cứ",)))


# quyết định khen thưởng: trích yếu chỉ có tên hình thức khen, không nói khen ai
AWARD = re.compile(r"^\W*(?:về việc |v/v )?(?:truy tặng|phong tặng|tặng thưởng|tặng|khen thưởng|công nhận)\b.{0,60}"
                   r"(?:bằng khen|huân chương|huy chương|danh hiệu|kỷ niệm chương|cờ thi đua|giải thưởng)", re.I)


def doc_text(abstract: str | None, org: str | None) -> str:
    """Chữ đưa vào model cho một văn bản: trích yếu, cơ quan trong ngoặc; train và chấm cũng dựng y như thế."""
    return f"{(abstract or '').strip()} ({(org or '').strip()})"


def link_type(text: str, symbol: str | None) -> tuple[str, str | None]:
    """Loại quan hệ theo 60 ký tự đứng trước số ký hiệu của ứng viên trong văn bản đang xem; không thấy số ký hiệu hay
    không có chữ nào thì RELATED. Trả kèm chữ đã khớp để ghi vào lý do."""
    symbol = (symbol or "").strip()
    if len(symbol) < 3:
        return "RELATED", None
    at = text.upper().find(symbol.upper())
    if at < 0:
        return "RELATED", None
    before = text[max(0, at - 60):at].lower()
    for kind, words in LINK_WORDS:
        for word in words:
            if word in before:
                return kind, word
    return "RELATED", None


def choose(doc: dict, candidates: list[dict], scores: list[float], threshold: float) -> list[dict]:
    """Tối đa MAX_ITEMS ứng viên có điểm từ ngưỡng trở lên, điểm cao trước, theo khuôn RelatedItem của hệ thống:
    id, linkType, reason (tối đa 160 ký tự), confidence."""
    text = f"{doc.get('abstract') or ''}\n{doc.get('text') or ''}"
    items = []
    award = AWARD.search(doc.get("abstract") or "")
    for candidate, score in sorted(zip(candidates, scores), key=lambda pair: -pair[1]):
        if score < threshold or len(items) >= MAX_ITEMS:
            break
        # hai quyết định "Về việc tặng Bằng khen của Thủ tướng Chính phủ" trùng trích yếu nhưng khen hai nơi khác nhau, nên
        # chỉ gợi ý khi văn bản đang xem nhắc số ký hiệu của quyết định kia
        symbol = (candidate.get("symbolNumber") or "").strip()
        if award and AWARD.search(candidate.get("abstract") or "") and not (
                len(symbol) > 2 and symbol.upper() in text.upper()):
            continue
        kind, word = link_type(text, candidate.get("symbolNumber"))
        if word:
            reason = f"Văn bản đang xem nhắc số ký hiệu {candidate.get('symbolNumber')} sau chữ “{word}”"
        else:
            reason = f"Cùng vụ việc, chủ đề theo trích yếu (độ liên quan {score:.2f})".replace(".", ",")
        items.append({"id": str(candidate["id"]), "linkType": kind, "reason": reason[:160],
                      "confidence": round(score, 3)})
    return items


class RelatedModel:
    """Nạp model theo thư mục, chạy trên CPU, giữ một bản trong bộ nhớ; thư mục đổi (phát hành bản mới) thì nạp lại.
    Một khoá chung cho cả nạp lẫn chạy, vì máy chủ gọi từ nhiều thread."""

    def __init__(self, device: str = "cpu"):
        self.lock = threading.Lock()
        self.device = device
        self.folder: Path | None = None
        self.model = self.tokenizer = self.remap = None
        self.report: dict = {}
        self.pool: Pool | None = None

    @staticmethod
    def available(folder: Path | None) -> bool:
        return folder is not None and (folder / "config.json").exists()

    def _load(self, folder: Path) -> None:
        if self.folder == folder:
            return
        # thư mục model đủ tokenizer và weights; hai biến này chặn transformers hỏi Hugging Face khi không có mạng
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        import numpy as np
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.torch = torch
        self.model = AutoModelForSequenceClassification.from_pretrained(folder, dtype=torch.float32).to(self.device).eval()
        self.tokenizer = AutoTokenizer.from_pretrained(folder)
        remap = folder / "remap.npy"
        self.remap = torch.from_numpy(np.load(remap)).long() if remap.exists() else None
        report = folder / "report.json"
        self.report = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {}
        self.folder = folder

    def scores(self, folder: Path, query: str, candidates: list[str]) -> list[float]:
        """Điểm 0-1 của từng cặp (query, ứng viên), cùng thứ tự với candidates."""
        if not candidates:
            return []
        with self.lock:
            self._load(folder)
            if self.device != "cpu" or len(candidates) == 1:
                return self._batch(query, candidates)
            # trên CPU mỗi cặp chạy riêng, không gom lô: gom lô thì cặp ngắn phải đệm cho bằng cặp dài nhất
            if self.pool is None:
                self.pool = Pool(max(1, cpu_threads() // 2), threads=2)
            order = sorted(range(len(candidates)), key=lambda i: -len(candidates[i]))
            found = self.pool.map(lambda i: self._batch(query, [candidates[i]])[0], order)
            scores = [0.0] * len(candidates)
            for i, score in zip(order, found):
                scores[i] = score
            return scores

    def _batch(self, query: str, candidates: list[str]) -> list[float]:
        torch = self.torch
        enc = self.tokenizer([query] * len(candidates), candidates, padding=True, truncation=True,
                             max_length=self.report.get("max_length", MAX_LENGTH), return_tensors="pt")
        if self.remap is not None:
            enc["input_ids"] = self.remap[enc["input_ids"]]
        enc = {k: v.to(self.device) for k, v in enc.items()}
        with torch.no_grad():
            logits = self.model(**enc).logits[:, 0]
        return torch.sigmoid(logits.float()).tolist()

    def settings(self, folder: Path) -> dict:
        """report.json của model: ngưỡng điểm chọn trên tập val (min_score) và số đo lúc train."""
        with self.lock:
            self._load(folder)
            return self.report
