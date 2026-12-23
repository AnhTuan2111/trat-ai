"""Chọn mục thời hạn lưu trữ cho tác vụ trat-retention.

Hệ thống gửi văn bản (loại, lĩnh vực, trích yếu, cơ quan ban hành) cùng tới 80 mục của Bảng thời hạn lưu trữ, mỗi mục
có mã, tên, nhóm, số năm, rồi chờ 20 giây. Văn bản chỉ khớp đúng một mục theo loại hay lĩnh vực thì hệ thống tự chọn,
không gọi Trát; Trát nhận những văn bản còn lại.

Bảng có hai kiểu mục. Mục chuyên môn nêu chủ đề cụ thể ("Hồ sơ về giới hạn cấp tín dụng"); mục chung nằm ở nhóm "Hồ
sơ, tài liệu chung" và xếp theo hình thức, nơi gửi ("Công văn trao đổi ... của các cơ quan gửi đến", "Tập văn bản gửi
chung: Chủ trương, đường lối ... pháp luật"). Lời nhắc của hệ thống dặn ưu tiên mục chuyên môn, chỉ dùng mục chung khi
không mục nào nêu đúng chủ đề. Trát làm theo hai bước:

1. Chấm các mục chuyên môn bằng cross-encoder của trat-related (trat/relatedmodel.py), tối đa MAX_SCORED mục có nhiều
   chữ chung nhất, trộn nửa nửa với điểm trùng từ có trọng số IDF; mục cao nhất đạt MIN_SCORE thì chọn.
2. Không mục nào đạt thì chọn mục chung theo hình thức: văn bản quy phạm hay quyết định ban hành quy định thì mục "Chủ
   trương, đường lối ... pháp luật", thông báo kết luận thì mục thông báo kết luận, công văn thì mục công văn trao đổi
   (của Ngân hàng Nhà nước hay của cơ quan khác gửi đến), báo cáo thì mục báo cáo, còn lại mục "Gửi để biết". Mục chung
   tìm theo tên trong danh sách hệ thống gửi, không theo mã, nên bảng đổi mã vẫn chạy.

Đo trên 90 văn bản gắn tay (45 thông tư, quyết định của Ngân hàng Nhà nước, 45 văn bản của Chính phủ) với bảng của Văn
bản hợp nhất 88/2026/VBHN-NHNN: số liệu và cách đo ở scripts/bench_retention.py.
"""
import math
import re

MIN_SCORE = 0.5
LEX_WEIGHT = 0.5
# Số mục chuyên môn tối đa đem chấm bằng cross-encoder, lấy các mục trùng từ cao nhất. Trên cụm chấm 40 mục mất 52-55 giây,
# quá 20 giây hệ thống chờ. Đo ngày 23/12/2026 trên 90 văn bản gắn tay, gửi 80 mục: chấm 5, 8, 12, 20 hay 30 mục đều chọn y
# như chấm 40 mục, tới mức 3 mục mới có một văn bản chọn khác.
MAX_SCORED = 12
STOP = set("của và các về cho trong với đối theo tại được có một số điều thông tư quy định sửa đổi bổ sung hướng dẫn "
           "ngân hàng nhà nước việt nam hồ sơ tài liệu tổ chức tín dụng chi nhánh nước ngoài việc là những từ đến này "
           "năm".split())
LEGAL = ("Luật", "Bộ luật", "Nghị định", "Thông tư", "Thông tư liên tịch", "Nghị quyết", "Pháp lệnh", "Văn bản hợp nhất",
         "Hiến pháp")


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", (text or "").lower()) if w not in STOP and not w.isdigit()}


def query(doc: dict) -> str:
    """Câu hỏi cho cross-encoder: trích yếu, bỏ phần mở "Sửa đổi, bổ sung một số điều của Thông tư số ..." vì phần đó
    giống nhau ở mọi thông tư sửa đổi và làm điểm của mọi mục trông như nhau."""
    a = (doc.get("abstract") or "").strip()
    b = re.sub(r"^(Về việc )?sửa đổi, bổ sung (một số điều|Điều \d+[^,]*?) ((của|tại) )?(các |một số )?Thông tư"
               r"( số [\w/-]+)?( ngày [\d/]+| ngày \d+ tháng \d+ năm \d+)?( của Thống đốc Ngân hàng Nhà nước"
               r"( Việt Nam)?)?\s*", "", a, flags=re.I)
    b = re.sub(r"được sửa đổi, bổ sung bởi.*$", "", b).strip()
    return b or a


def period_text(p: dict) -> str:
    """Một mục của bảng thành một câu: tên mục, kèm tên nhóm đã bỏ chữ "Hồ sơ, tài liệu" ở đầu."""
    group = re.sub(r"^Hồ sơ, tài liệu\s*", "", (p.get("group") or "").strip())
    return f"{(p.get('name') or '').strip()} ({group})" if group else (p.get("name") or "").strip()


def is_general(p: dict) -> bool:
    """Mục chung theo hình thức: nhóm "Hồ sơ, tài liệu chung ..."."""
    return bool(re.match(r"\s*Hồ sơ, tài liệu chung", p.get("group") or "", re.I))


def lexical(q: str, periods: list[dict]) -> list[float]:
    """Phần trọng số IDF của các chữ trong câu hỏi mà tên mục cũng có; IDF tính trên chính các mục hệ thống gửi."""
    names = [words(p.get("name")) for p in periods]
    df: dict[str, int] = {}
    for ws in names:
        for w in ws:
            df[w] = df.get(w, 0) + 1
    idf = {w: math.log(len(periods) / n) for w, n in df.items()}
    qw = words(q)
    total = 1 + sum(idf.get(w, 0) for w in qw)
    return [sum(idf.get(w, 0) for w in qw & ws) / total for ws in names]


def _find(periods: list[dict], *patterns: str) -> dict | None:
    """Mục chung đầu tiên có tên khớp mọi pattern."""
    for p in periods:
        if is_general(p) and all(re.search(x, p.get("name") or "", re.I) for x in patterns):
            return p
    return None


def by_form(doc: dict, periods: list[dict]) -> dict | None:
    """Mục chung theo loại văn bản và nơi ban hành, tìm theo tên mục."""
    kind = (doc.get("docType") or "").strip()
    abstract = (doc.get("abstract") or "").lower()
    state_bank = (doc.get("issuingOrg") or "").startswith("Ngân hàng Nhà nước")
    if kind == "Thông báo" and "kết luận" in abstract:
        wants = [("Thông báo ý kiến, kết luận", "Ngân hàng Nhà nước" if state_bank else "đơn vị, tổ chức")]
    elif kind in LEGAL or (kind == "Quyết định" and re.search(r"quy định|quy chế", abstract)):
        wants = [("Chủ trương, đường lối",)]
    elif kind == "Công văn":
        wants = [("Công văn trao đổi", "Của Ngân hàng Nhà nước" if state_bank else "gửi đến")]
    elif kind == "Báo cáo":
        wants = [("Kế hoạch, báo cáo",)]
    else:
        wants = []
    for pats in wants + [("Gửi để biết",), ("Chủ trương, đường lối",)]:
        p = _find(periods, *pats)
        if p:
            return p
    return None


def choose(doc: dict, periods: list[dict], scores: list[float] | None) -> dict:
    """Kết quả theo khuôn Retention của hệ thống: id, reason, confidence. scores là điểm cross-encoder theo thứ tự
    periods; None khi model chưa có, lúc đó chỉ dùng điểm trùng từ."""
    q = query(doc)
    lex = lexical(q, periods)
    mixed = [(1 - LEX_WEIGHT) * s + LEX_WEIGHT * l for s, l in zip(scores, lex)] if scores else lex
    special = [i for i, p in enumerate(periods) if not is_general(p)]
    if special:
        best = max(special, key=lambda i: mixed[i])
        if mixed[best] >= MIN_SCORE:
            p = periods[best]
            return {"id": str(p.get("id")), "reason": f"Nội dung văn bản khớp mục “{(p.get('name') or '')[:120]}”",
                    "confidence": round(min(0.85, 0.4 + mixed[best] / 2), 2)}
    p = by_form(doc, periods)
    if not p:
        return {"id": None, "reason": "Không có mục nào khớp nội dung hay hình thức văn bản", "confidence": 0.0}
    return {"id": str(p.get("id")),
            "reason": f"Không mục chuyên môn nào nêu đúng chủ đề; chọn mục chung theo hình thức "
                      f"{(doc.get('docType') or 'văn bản').lower()}",
            "confidence": 0.5}
