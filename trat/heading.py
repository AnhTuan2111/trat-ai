"""Tên cơ quan ở góc trên bên trái và chức vụ người ký, đọc bằng luật theo thể thức Nghị định 30/2020/NĐ-CP (issue #13).

Hai thứ này hệ thống quản lý văn bản cần cho trat-extract nhưng model trích thông tin không có nhãn cho chúng (cổng Chính
phủ chỉ ghi cơ quan ban hành dạng rút gọn, không ghi chức vụ), nên đọc từ bố cục chữ. Chữ vào có thể là lớp text của PDF
hay chữ OCR: Trát nối hai cột cùng hàng bằng " | ", hệ thống khác thì nối liền hay xuống dòng.
"""
import re

from trat.docmodel import fold

# Quốc hiệu, tiêu ngữ ở cột phải; chữ đã bỏ dấu, viết thường. Chỉ cần đầu quốc hiệu vì OCR hay đọc sai phần sau
# ("CHỦ TGHĨA")
NATIONAL = re.compile(r"cong\s*hoa\s+xa\s+h|doc\s+lap\s*-?\s*tu\s+do")
# Cột trái đã qua phần tên cơ quan: số ký hiệu, tên loại văn bản, trích yếu
STOP = re.compile(r"^\s*(\S+\s+)?so\s*[:\d]|^\s*v\s*/\s*v\b|^\s*(quyet dinh|nghi dinh|nghi quyet|thong tu|cong van|thong bao|"
                  r"chi thi|cong dien|bao cao|to trinh|ke hoach|luat|giay|bien ban|huong dan)\s*$")
NUMBER = re.compile(r"(?<![a-z])so\s*[:\d]")
# Dòng ngày ở cột phải: cột trái cùng hàng vẫn có thể là dòng cuối của tên cơ quan, sau đó thì hết
DATE = re.compile(r"ngay\s+\S*\s*thang")
# Khung chữ ký số của cơ quan sao gửi in đè lên góc trên ("Người ký: CỔNG THÔNG TIN ĐIỆN TỬ CHÍNH PHỦ")
STAMP = re.compile(r"nguoi\s+ky\s*:|e\s*mail\s*:|thoi\s+gian\s+ky|co\s+quan\s*:")
# Tên dài xuống dòng sau dấu phẩy hay một hư từ thì dòng dưới là phần tiếp, kể cả khi nó mở đầu như tên cơ quan
# ("... CHÍNH SÁCH TIỀN LƯƠNG," / "BẢO HIỂM XÃ HỘI ...")
OPEN_END = re.compile(r"(,|\b(va|ve|cua|thuoc|voi|sau|o|gan|tai|cho|tren|trong))\s*$")
# Chữ mở đầu tên một cơ quan; dòng in hoa không mở đầu bằng những chữ này là phần xuống dòng của tên ở dòng trên
HEADS = ("bo ", "cuc ", "so ", "uy ban", "ubnd", "hoi dong", "vu ", "vien ", "trung tam", "ban ", "van phong", "phong ",
         "tong cuc", "ngan hang", "cong ty", "tap doan", "tong cong ty", "chi nhanh", "quoc hoi", "chinh phu", "thu tuong",
         "chu tich", "truong ", "benh vien", "dang ", "dang uy", "tinh uy", "thanh uy", "huyen uy", "cong an", "bo chi huy",
         "toa an", "vien kiem sat", "kiem toan", "lien doan", "doan ", "hoc vien", "dai hoc", "kho bac", "bao hiem",
         "thanh tra", "chi cuc", "mat tran", "hoi ", "quan khu", "bo tu lenh")
# Đơn vị hành chính đứng sau "ỦY BAN NHÂN DÂN", "HỘI ĐỒNG NHÂN DÂN": luôn là phần xuống dòng của cùng một tên
PLACES = ("tinh ", "thanh pho ", "huyen ", "quan ", "thi xa ", "xa ", "phuong ", "thi tran ", "dac khu ")
PREFIX = re.compile(r"^\s*(tm|kt|tl|tuq|q|ttl)\s*\.", re.I)
INNER_PREFIX = re.compile(r"\s(TM|KT|TL|TUQ|TTL)\s*\.")


def _letters(text: str) -> list[str]:
    return [c for c in text if c.isalpha()]


def _upper(text: str) -> bool:
    letters = _letters(text)
    return len(letters) >= 2 and sum(c.isupper() for c in letters) >= 0.8 * len(letters)


def _left_column(line: str) -> str:
    """Bỏ quốc hiệu, tiêu ngữ khỏi một dòng phần đầu; còn lại là chữ cột trái (tên cơ quan) hoặc chuỗi rỗng."""
    part = line.split("|")[0]
    folded = fold(part)
    match = NATIONAL.search(folded)
    if match:
        part = part[:match.start()]
    return part.strip(" -_.\t")


def org_names(text: str, max_lines: int = 10) -> tuple[str | None, str | None]:
    """(cơ quan ban hành, cơ quan chủ quản) ở góc trên bên trái; không đọc được thì None."""
    pieces: list[str] = []
    for line in text.splitlines()[:max_lines]:
        folded = fold(line)
        if STAMP.search(folded):
            continue
        part = _left_column(line)
        if STOP.search(fold(part)):
            break
        number = NUMBER.search(fold(part))  # "Số" lẫn giữa dòng khi OCR nối dấu đến, chữ ký số vào cùng hàng
        if number:
            part = part[:number.start()].strip(" -_.\t")
        # tên cơ quan nào cũng từ hai chữ trở lên; bỏ mẩu ký hiệu lẻ như "TT-ĐT", "TTĐT" của dấu đến, bút phê
        if len(part.split()) >= 2 and len(_letters(part)) >= 4 and _upper(part):
            pieces.append(" ".join(part.split()))
        if number or DATE.search(folded):
            break
    groups: list[str] = []
    for part in pieces:
        folded = fold(part) + " "
        after_people = groups and fold(groups[-1]).endswith("nhan dan")
        open_end = groups and OPEN_END.search(fold(groups[-1]))
        if groups and (open_end or (after_people and folded.startswith(PLACES)) or not folded.startswith(HEADS)):
            groups[-1] += " " + part
        else:
            groups.append(part)
    if not groups:
        return None, None
    return groups[-1], (groups[-2] if len(groups) >= 2 else None)


# Chữ có trong mọi chức vụ người ký thường gặp; chữ đã bỏ dấu, viết thường
TITLE = re.compile(r"truong|\bpho\b|chu tich|chu nhiem|thu tuong|giam doc|thong doc|chanh an|chanh van phong|"
                   r"chanh thanh tra|bi thu|uy vien|tong kiem toan|tong thu ky")


def signer_title(text: str, name: str, window: int = 25) -> str | None:
    """Chức vụ thật của người ký: dòng in hoa có chữ chỉ chức vụ gần nhất phía trên dòng có tên, cùng các dòng in hoa
    liền trên nó, dừng ở dòng "KT.", "TM.", "TL.". Khối ký nằm ở cột phải, cùng hàng với danh sách nơi nhận ở cột trái:
    dòng có " | " thì chỉ xét phần sau dấu đó, dòng không có thì bỏ qua các mục nơi nhận ("- Lưu: VT;")."""
    key = fold(" ".join(name.split()))
    if len(key) < 4:
        return None
    lines = text.splitlines()
    at = next((i for i in range(len(lines) - 1, -1, -1) if key in fold(" ".join(lines[i].split()))), None)
    if at is None:
        return None
    title: list[str] = []
    for line in reversed(lines[max(0, at - window):at]):
        part = line.split("|")[-1].strip().lstrip("-").strip()
        if PREFIX.match(part):
            break
        inner = INNER_PREFIX.search(part)  # OCR gộp hai dòng "PHÓ THỐNG ĐỐC KT. THỐNG ĐỐC": phần trước "KT." là chức vụ
        stop = inner is not None
        if inner:
            part = part[:inner.start()].strip()
        candidate = (len(_letters(part)) >= 3 and _upper(part) and not re.search(r"[;:()]", part)
                     and (title or TITLE.search(fold(part))))
        if candidate:
            title.insert(0, " ".join(part.split()))
            if len(title) == 3:
                break
        elif title:
            break
        if stop:
            break
    return " ".join(title) or None
