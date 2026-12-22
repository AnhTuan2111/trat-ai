"""Gợi ý nơi xử lý văn bản đến cho tác vụ trat-route (issue #64).

Hệ thống quản lý văn bản gửi văn bản đến (trích yếu, cơ quan gửi, loại) cùng các ứng viên người dùng đang chọn ở bước
phân phối hay giao việc: đơn vị kèm chức năng nhiệm vụ, hay cán bộ kèm chức danh, đơn vị, nhiệm vụ. Trát chấm mức khớp
giữa văn bản và từng ứng viên bằng bi-encoder (trat/routemodel.py) rồi trả tối đa ba ứng viên khớp nhất: mục đầu là chủ
trì, các mục sau là phối hợp.

server/provider.py gọi các hàm ở đây; scripts/bench_route.py chấm trên bộ nhãn tự gắn ở datasets/route.
"""
MAX_ITEMS = 3
# hệ thống gửi tới 80 ứng viên và chờ 20 giây; lần đầu gặp một danh sách, bi-encoder mã hoá mỗi ứng viên có chức năng
# nhiệm vụ dài mất khoảng 0,3 giây trên CPU laptop, nên giữ 40 ứng viên để lần đầu vẫn kịp
ROUTE_MAX_SCORED = 40


def doc_text(doc: dict) -> str:
    """Văn bản đến thành một câu cho model: "<loại> của <cơ quan gửi>: <trích yếu>"; thiếu phần nào thì bỏ."""
    head = " của ".join(x for x in ((doc.get("docType") or "").strip(), (doc.get("issuingOrg") or "").strip()) if x)
    abstract = (doc.get("abstract") or "").strip()
    return f"{head}: {abstract}" if head and abstract else head or abstract


def candidate_text(c: dict) -> str:
    """Ứng viên thành một câu: tên (cán bộ thì kèm chức danh, đơn vị) rồi chức năng nhiệm vụ."""
    name = ", ".join(x for x in ((c.get("name") or "").strip(), (c.get("title") or "").strip(),
                                 (c.get("unit") or "").strip()) if x)
    duties = (c.get("duties") or "").strip()
    return f"{name}: {duties}" if duties else name


def choose(candidates: list[dict], scores: list[float], history: list[dict] | None,
           pool: int | None = None) -> list[dict]:
    """Tối đa MAX_ITEMS ứng viên điểm cao nhất, theo khuôn ROUTE của hệ thống: id, role, reason, confidence.

    confidence là phần điểm của ứng viên trên tổng điểm các ứng viên, nên các mục cộng lại không quá 1; ứng viên không
    có chức năng nhiệm vụ và chưa từng chủ trì văn bản của cơ quan gửi thì tối đa 0,5, theo lời nhắc của hệ thống. pool là
    số ứng viên hệ thống gửi, ghi trong lời giải thích; thiếu thì lấy số ứng viên đã chấm.
    """
    counts = {str(h.get("id")): int(h.get("count") or 0) for h in history or [] if h.get("id") is not None}
    total = sum(scores) or 1.0
    order = sorted(range(len(candidates)), key=lambda i: -scores[i])[:MAX_ITEMS]
    pool = pool or len(candidates)
    items = []
    for rank, i in enumerate(order):
        c = candidates[i]
        cid = str(c.get("id"))
        confidence = scores[i] / total
        if not (c.get("duties") or "").strip() and not counts.get(cid):
            confidence = min(confidence, 0.5)
        what = "Chức năng nhiệm vụ" if (c.get("duties") or "").strip() else "Tên"
        reason = f"{what} khớp nội dung văn bản nhất trong {pool} ứng viên" if rank == 0 else \
            f"{what} khớp nội dung văn bản, xếp thứ {rank + 1} trong {pool} ứng viên"
        if counts.get(cid):
            reason += f"; đã chủ trì {counts[cid]} văn bản của cơ quan gửi trong 12 tháng"
        items.append({"id": cid, "role": "PRIMARY" if rank == 0 else "COORDINATE", "reason": reason[:160],
                      "confidence": round(confidence, 2)})
    return items
