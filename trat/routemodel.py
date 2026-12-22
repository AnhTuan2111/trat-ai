"""Chấm mức khớp giữa văn bản đến và từng nơi xử lý cho tác vụ trat-route (issue #64).

Model là bi-encoder intfloat/multilingual-e5-base đã fine-tune (scripts.train_route): văn bản đến và mô tả của từng
ứng viên (đơn vị, cán bộ) được mã hoá riêng thành vector, điểm là cosine giữa hai vector. Cross-encoder phải đọc lại
cặp (văn bản, ứng viên) cho từng ứng viên nên mất khoảng 13 giây cho 17 ứng viên trên CPU laptop; bi-encoder chỉ mã hoá
văn bản đến một lần, còn vector của ứng viên giữ trong bộ nhớ đệm theo chữ mô tả, vì danh sách đơn vị và cán bộ của một
cơ quan ít đổi. Lần đầu gặp một danh sách thì phải mã hoá nó, khoảng 0,3 giây mỗi ứng viên có chức năng nhiệm vụ dài.

Điểm trả ra là softmax của cosine chia nhiệt độ lúc train, nên các ứng viên cộng lại bằng 1 và trat/route.py lấy luôn
làm độ tin cậy. Tiền tố "query: ", "passage: " là cách e5 phân biệt câu hỏi với đoạn văn, bỏ đi thì điểm tụt.
server/provider.py dùng lớp RouteModel; scripts.bench_route, scripts.train_route dùng để chấm và train.
"""
import json
import os
import threading
from collections import OrderedDict
from pathlib import Path

from trat import ROOT

# chỗ để model khi máy chủ chưa có model/releases.json, như lúc chạy ở máy cá nhân
ROUTE_DIR = ROOT / "model" / "route" / "route-e5-base-v1"
# số đo lúc train (scripts.train_route); report.json của model ghi đè được
DEFAULTS = {"query_prefix": "query: ", "passage_prefix": "passage: ", "temperature": 0.05,
            "query_max_length": 128, "passage_max_length": 256}
CACHE_SIZE = 4000


class RouteModel:
    """Nạp model theo thư mục, chạy trên CPU, giữ một bản trong bộ nhớ; thư mục đổi (phát hành bản mới) thì nạp lại.
    Một khoá chung cho nạp, chạy và bộ đệm vector, vì máy chủ gọi từ nhiều thread."""

    def __init__(self, device: str = "cpu"):
        self.lock = threading.Lock()
        self.device = device
        self.folder: Path | None = None
        self.model = self.tokenizer = None
        self.settings: dict = dict(DEFAULTS)
        self.cache: OrderedDict[str, object] = OrderedDict()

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
        self.model = AutoModel.from_pretrained(folder, dtype=torch.float32).to(self.device).eval()
        self.tokenizer = AutoTokenizer.from_pretrained(folder)
        report = folder / "report.json"
        saved = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {}
        self.settings = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
        self.cache.clear()
        self.folder = folder

    def _encode(self, texts: list[str], max_length: int):
        """Vector đã chuẩn hoá độ dài 1 của từng câu: trung bình vector các token (bỏ token đệm), như lúc train."""
        torch = self.torch
        out = []
        for start in range(0, len(texts), 16):
            enc = self.tokenizer(texts[start:start + 16], padding=True, truncation=True, max_length=max_length,
                                 return_tensors="pt").to(self.device)
            with torch.no_grad():
                hidden = self.model(**enc).last_hidden_state
            mask = enc["attention_mask"].unsqueeze(-1).to(hidden.dtype)
            out.append(torch.nn.functional.normalize((hidden * mask).sum(1) / mask.sum(1), dim=-1))
        return torch.cat(out)

    def scores(self, folder: Path, query: str, candidates: list[str]) -> list[float]:
        """Điểm của từng ứng viên, cùng thứ tự với candidates, cộng lại bằng 1."""
        if not candidates:
            return []
        with self.lock:
            self._load(folder)
            torch, s = self.torch, self.settings
            missing = [c for c in dict.fromkeys(candidates) if c not in self.cache]
            if missing:
                for text, vec in zip(missing, self._encode([s["passage_prefix"] + c for c in missing],
                                                           s["passage_max_length"])):
                    self.cache[text] = vec
                while len(self.cache) > CACHE_SIZE:
                    self.cache.popitem(last=False)
            for c in candidates:
                self.cache.move_to_end(c)
            units = torch.stack([self.cache[c] for c in candidates])
            q = self._encode([s["query_prefix"] + query], s["query_max_length"])[0]
            return torch.softmax(units @ q / s["temperature"], dim=0).tolist()
