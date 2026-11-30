"""Chấm độ gần giữa trích yếu và từng tên lĩnh vực trong danh sách của cơ quan (issue #17).

Mỗi cơ quan tự đặt danh sách lĩnh vực ("Tín dụng", "Kế toán"...), nên không có bộ phân loại cố định nào dùng chung được.
Model là multilingual-e5-small đã fine-tune (scripts.train_field): trích yếu đưa vào dạng "query: <trích yếu>", mỗi tên
dạng "passage: lĩnh vực <tên>", lấy vector trung bình các token rồi chuẩn hoá, độ gần là cosine. Vector của tên được giữ
lại, vì mỗi cơ quan gửi lại cùng một danh sách ở mọi request; chỉ trích yếu phải mã hoá mỗi lần.
server/provider.py dùng lớp FieldModel và hàm name_hits; scripts.train_field, scripts.bench_field dùng FieldModel để chấm.
"""
import json
import os
import re
import threading
from pathlib import Path

from trat import ROOT
from trat.docmodel import fold

# chỗ để model khi máy chủ chưa có model/releases.json, như lúc chạy ở máy cá nhân
FIELD_DIR = ROOT / "model" / "field" / "field-e5-small"
TEMPLATE, QUERY, PASSAGE = "lĩnh vực {}", "query: ", "passage: "


def words(text: str) -> str:
    """Chữ bỏ dấu, viết thường, mọi ký tự không phải chữ cái hay chữ số thành một dấu cách, có dấu cách hai đầu để so
    nguyên tiếng: "tín dụng" khớp "Báo cáo tín dụng quý III" nhưng "an" không khớp "an toàn" hay "ban"."""
    return " " + " ".join(re.findall(r"[a-z0-9]+", fold(text))) + " "


def name_hits(text: str, catalog: list[str]) -> list[str]:
    """Các tên trong danh sách xuất hiện nguyên vẹn trong text, so sau khi bỏ dấu."""
    folded = words(text)
    return [name for name in catalog if words(name).strip() and words(name) in folded]


class FieldModel:
    """Nạp model theo thư mục, chạy trên CPU, giữ một bản trong bộ nhớ; thư mục đổi (phát hành bản mới) thì bỏ bản cũ
    cùng các vector tên đã tính. Một khoá chung cho cả nạp lẫn chạy, vì máy chủ gọi từ nhiều thread."""

    def __init__(self, device: str = "cpu"):
        self.lock = threading.Lock()
        self.device = device
        self.folder: Path | None = None
        self.model = self.tokenizer = None
        self.report: dict = {}
        self.names: dict[str, object] = {}

    @staticmethod
    def available(folder: Path | None) -> bool:
        return folder is not None and (folder / "config.json").exists()

    def _load(self, folder: Path) -> None:
        if self.folder == folder:
            return
        # thư mục model đủ tokenizer và weights; hai biến này chặn transformers hỏi Hugging Face khi không có mạng
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        import torch
        from transformers import AutoModel, AutoTokenizer
        self.torch = torch
        self.model = AutoModel.from_pretrained(folder).to(self.device).eval()
        self.tokenizer = AutoTokenizer.from_pretrained(folder)
        report = folder / "report.json"
        self.report = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {}
        self.names, self.folder = {}, folder

    def _encode(self, texts: list[str], max_length: int):
        torch = self.torch
        enc = self.tokenizer(texts, padding=True, truncation=True, max_length=max_length, return_tensors="pt").to(self.device)
        with torch.no_grad():
            hidden = self.model(**enc).last_hidden_state
        mask = enc["attention_mask"].unsqueeze(-1).float()
        return torch.nn.functional.normalize((hidden * mask).sum(1) / mask.sum(1), dim=-1)

    def _name_vectors(self, catalog: list[str]):
        template = self.report.get("template", TEMPLATE)
        missing = [name for name in dict.fromkeys(catalog) if name not in self.names]
        for start in range(0, len(missing), 64):
            chunk = missing[start:start + 64]
            for name, vector in zip(chunk, self._encode([PASSAGE + template.format(n) for n in chunk], 48)):
                self.names[name] = vector
        return self.torch.stack([self.names[name] for name in catalog])

    def scores(self, folder: Path, abstracts: list[str], catalog: list[str]) -> list[list[float]]:
        """Cosine giữa từng trích yếu và từng tên trong danh sách."""
        with self.lock:
            self._load(folder)
            names = self._name_vectors(catalog)
            out = []
            for start in range(0, len(abstracts), 64):
                queries = self._encode([QUERY + a for a in abstracts[start:start + 64]], 128)
                out += (queries @ names.T).tolist()
            return out

    def settings(self, folder: Path) -> dict:
        """report.json của model: min_cosine và bảng độ tin cậy theo cosine do scripts.train_field chọn."""
        with self.lock:
            self._load(folder)
            return self.report
