"""Nạp model VietOCR; scripts.read_page, scripts.score, scripts.finetune, scripts.pdf_lines dùng chung.

Cfg.load_config_from_name của VietOCR tải tệp cấu hình từ vocr.vn mỗi lần gọi, còn weights gốc nằm trong %TEMP%
mà Windows có thể dọn. Nên lần đầu (có mạng) mình lưu cả hai vào model/vietocr/base/, từ đó chạy không cần mạng.
"""
import shutil

from vietocr.tool.config import Cfg
from vietocr.tool.predictor import Predictor
from vietocr.tool.utils import download_weights

from trat import ROOT

LOCAL = ROOT / "model" / "vietocr" / "base"



def load_config(name: str) -> Cfg:
    config_file = LOCAL / f"{name}.yml"
    if config_file.exists():
        config = Cfg.load_config_from_file(config_file)
    else:
        config = Cfg.load_config_from_name(name)
        LOCAL.mkdir(parents=True, exist_ok=True)
        config.save(config_file)
    weights_file = LOCAL / f"{name}.pth"
    if not weights_file.exists():
        LOCAL.mkdir(parents=True, exist_ok=True)
        shutil.copy(download_weights(config["weights"]), weights_file)
    config["weights"] = config["pretrain"] = str(weights_file)
    return config


def load_recognizer(config_name: str, weights: str | None, device: str) -> Predictor:
    config = load_config(config_name)
    # weights của VietOCR đã gồm phần CNN nên không tải thêm vgg19 của ImageNet
    config["cnn"]["pretrained"] = False
    config["device"] = device
    if weights:
        config["weights"] = weights
    return Predictor(config)
