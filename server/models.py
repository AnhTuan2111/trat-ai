"""Tìm tệp weights VietOCR theo tên ghi trong cài đặt, cho máy chủ chưa phát hành trat-ocr qua model/releases.json."""
from trat import HOME


def weights_path(model_id: str) -> str | None:
    """base thì trả None để recognizer dùng weights gốc; còn lại là đường dẫn tệp .pth."""
    if model_id == "base":
        return None
    path = (HOME / model_id).resolve()
    if HOME.resolve() not in path.parents or path.suffix != ".pth" or not path.exists():
        raise ValueError(f"không có model {model_id}")
    return str(path)
