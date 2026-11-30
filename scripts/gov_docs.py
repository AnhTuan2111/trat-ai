"""Gom văn bản kèm đáp án từ vanban.chinhphu.vn để train và đo tác vụ trích thông tin, phân loại (issue #6).

    python -m scripts.gov_docs crawl datasets/docs --limit 600
    python -m scripts.gov_docs ids datasets/docs --start 220330 --limit 2400
    python -m scripts.gov_docs download datasets/docs
    python -m scripts.gov_docs fields datasets/docs [--merge-only]

Mỗi văn bản trên trang đó có một trang chi tiết ghi số ký hiệu, ngày ban hành, loại văn bản, cơ quan ban hành, người ký,
trích yếu và link PDF đính kèm. Đáp án do cơ quan nhập trên cổng, có thể sai vài chỗ.

"crawl" đi theo các trang liệt kê, nhưng các trang đó chỉ trả vài trăm văn bản. "ids" đi lùi theo docid từ --start:
docid là số nguyên tăng dần và gần như số nào cũng ứng với một văn bản (thử 20 số liên tiếp ngày 28/11/2026, cả 20 có).

Ghi ra <thư mục>/meta.jsonl (mỗi dòng một văn bản) và <thư mục>/pdf/<docid>.pdf. Chạy lại thì bỏ qua văn bản đã có.
robots.txt của trang cho phép tải; mỗi request cách nhau một giây.

"fields" thu lĩnh vực của văn bản (issue #17). Trang chi tiết không ghi lĩnh vực, nhưng form tìm kiếm ở trang hệ thống
văn bản lọc được theo lĩnh vực, nên tìm lần lượt từng nhóm văn bản (classid) với từng lĩnh vực. Mỗi lần tìm ghi một dòng
vào <thư mục>/fields-queries.jsonl (chạy lại thì bỏ qua lần tìm đã có), xong thì gộp theo docid thành
<thư mục>/fields.jsonl: {"docid", "number", "date", "summary", "type", "fields": [...]}. "type" lấy từ meta.jsonl khi
văn bản có ở đó, không thì null, vì trang kết quả tìm kiếm không ghi loại. --merge-only chỉ gộp lại từ
fields-queries.jsonl đã có, không gọi ra mạng. Lệnh này không ghi vào meta.jsonl.

Bộ dữ liệu ngày 30/11/2026 thu bằng --years 2026,2025,2024,2013,2012: 847 lần tìm, 26.553 văn bản có lĩnh vực, 79
lĩnh vực, khớp 5.769/6.520 văn bản của meta.jsonl.
"""
import argparse
import html
import http.client
import json
import math
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

SITE = "https://vanban.chinhphu.vn"
FIELDS = {"Số ký hiệu": "number", "Ngày ban hành": "date", "Loại văn bản": "type", "Cơ quan ban hành": "issuer",
          "Người ký": "signer", "Trích yếu": "summary"}
MAX_BYTES = 12 * 1024 ** 2


def get(url: str, data: bytes | None = None, timeout: int = 60) -> bytes:
    """GET, hay POST khi có data (form tìm kiếm của lệnh fields)."""
    request = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def listing_urls():
    """Các trang liệt kê theo nhóm loại văn bản và nhóm cơ quan, mỗi nhóm vài trang, để có đủ loại văn bản. classid 1 là
    văn bản quy phạm pháp luật; classid 2, 3 là văn bản chỉ đạo điều hành (công văn, thông báo, kế hoạch...)."""
    for page in range(1, 9):
        for classid in (2, 3):
            yield f"{SITE}/he-thong-van-ban?classid={classid}&mode=1&pageindex={page}"
    for group in ("typegroupid", "orggroupid"):
        for value in range(1, 13):
            for page in range(1, 4):
                yield f"{SITE}/he-thong-van-ban?classid=1&mode=1&{group}={value}&pageindex={page}"


def parse(page: str) -> dict:
    row = {}
    for label, key in FIELDS.items():
        match = re.search(rf'<td class="col1"[^>]*>\s*{label}\s*</td>\s*<td>(.*?)</td>', page, re.S)
        if match:
            row[key] = html.unescape(re.sub(r"<[^>]+>|\s+", " ", match[1])).strip()
    row["pdfs"] = re.findall(r'href="(https://datafiles\.chinhphu\.vn/[^"]+?\.pdf)"', page)
    return row


def crawl(folder: Path, limit: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    meta = folder / "meta.jsonl"
    seen = {json.loads(line)["docid"] for line in meta.read_text(encoding="utf-8").splitlines()} if meta.exists() else set()
    docids = []
    for url in listing_urls():
        try:
            for docid in re.findall(r"docid=(\d+)", get(url).decode("utf-8", errors="replace")):
                if docid not in seen and docid not in docids:
                    docids.append(docid)
        except OSError as error:
            print(f"bỏ trang liệt kê {url}: {error}")
        time.sleep(1)
    print(f"{len(docids)} văn bản mới trên các trang liệt kê")
    with meta.open("a", encoding="utf-8") as output:
        for docid in docids[:max(limit - len(seen), 0)]:
            try:
                row = parse(get(f"{SITE}/?pageid=27160&docid={docid}").decode("utf-8", errors="replace"))
            except OSError as error:
                print(f"bỏ văn bản {docid}: {error}")
                continue
            if row.get("type") and row["pdfs"]:
                output.write(json.dumps({"docid": docid, **row}, ensure_ascii=False) + "\n")
                output.flush()
            time.sleep(1)


def crawl_ids(folder: Path, start: int, limit: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    meta = folder / "meta.jsonl"
    seen = {json.loads(line)["docid"] for line in meta.read_text(encoding="utf-8").splitlines()} if meta.exists() else set()
    count, docid, misses = len(seen), start, 0
    with meta.open("a", encoding="utf-8") as output:
        while count < limit and docid > 0 and misses < 200:
            if str(docid) not in seen:
                try:
                    row = parse(get(f"{SITE}/?pageid=27160&docid={docid}").decode("utf-8", errors="replace"))
                except OSError as error:
                    row = {}
                    print(f"bỏ văn bản {docid}: {error}")
                if row.get("type") and row.get("pdfs"):
                    output.write(json.dumps({"docid": str(docid), **row}, ensure_ascii=False) + "\n")
                    output.flush()
                    count, misses = count + 1, 0
                else:
                    misses += 1
                time.sleep(0.7)
            docid -= 1
    print(f"{count} văn bản trong {meta}, dừng ở docid {docid}")


def download(folder: Path) -> None:
    target = folder / "pdf"
    target.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(line) for line in (folder / "meta.jsonl").read_text(encoding="utf-8").splitlines()]
    for row in rows:
        path = target / f"{row['docid']}.pdf"
        if path.exists():
            continue
        try:
            data = get(row["pdfs"][0])
        except (OSError, http.client.HTTPException) as error:  # IncompleteRead khi máy chủ cắt kết nối giữa chừng
            print(f"bỏ PDF {row['docid']}: {error}")
            continue
        if data.startswith(b"%PDF") and len(data) <= MAX_BYTES:
            path.write_bytes(data)
        time.sleep(1)
    print(f"{len(list(target.glob('*.pdf')))} PDF trong {target}")


# ---- lĩnh vực qua form tìm kiếm (issue #17)

# Các nhóm văn bản (classid) có link trên trang hệ thống văn bản ngày 30/11/2026: 1 là văn bản quy phạm pháp luật, 2 và 3
# là văn bản chỉ đạo điều hành, các số còn lại là nhóm riêng của vài cơ quan. Nhóm 3, 2643, 2644 lúc đó tìm ra 0 văn bản.
FIELD_CLASSIDS = "1,2,3,189,509,2629,2643,2644"
FORM = "ctrl_191017_163$"  # tiền tố tên các ô của form tìm kiếm (ASP.NET WebForms)
# Một lần tìm trả tối đa 500 văn bản; chạm mức đó thì tìm lại theo từng năm trong ô chọn năm của form
CAP = 500
PAGE_ROWS = 50


def post_page(url: str, data: dict | None = None) -> str:
    """Thử ba lần: máy chủ của cổng hay cắt kết nối khi trả trang kết quả lớn."""
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    for attempt in range(3):
        try:
            return get(url, body, timeout=90).decode("utf-8", errors="replace")
        except (OSError, http.client.HTTPException):
            if attempt == 2:
                raise
            time.sleep(5)
    return ""


def form_state(page: str) -> dict:
    """Các ô ẩn của form (__VIEWSTATE, __EVENTVALIDATION...): mỗi lần POST phải gửi lại thì máy chủ mới nhận."""
    form = page[page.find("<form"):page.find("</form>")]
    state = {}
    for tag in re.findall(r'<input[^>]*type="hidden"[^>]*>', form):
        name, value = re.search(r'name="([^"]*)"', tag), re.search(r'value="([^"]*)"', tag)
        if name:
            state[name[1]] = html.unescape(value[1]) if value else ""
    return state


def select_options(page: str, name: str) -> list[tuple[str, str]]:
    """(giá trị, chữ) của một ô chọn, bỏ dòng "Tất cả" có giá trị 0."""
    start = page.find(name)
    block = page[start:page.find("</select>", start)]
    return [(v, html.unescape(t).strip()) for v, t in re.findall(r'<option[^>]*value="(\d+)">([^<]*)', block) if v != "0"]


def result_rows(page: str) -> tuple[list[list[str]], int]:
    """Các dòng [docid, số ký hiệu, ngày, trích yếu] của một trang kết quả và tổng số kết quả máy chủ báo."""
    rows, seen = [], set()
    for tr in page.split("<tr>"):
        link = re.search(r"<a href='/\?pageid=27160&docid=(\d+)[^']*'>\s*<span class=\"code\">([^<]*)</span>", tr)
        if not link or link[1] in seen:
            continue
        seen.add(link[1])
        date = re.search(r'<span class="issued-date">([^<]*)</span>', tr)
        summary = re.search(r'<span class="substract">(.*?)</span>', tr, re.S)
        rows.append([link[1], html.unescape(link[2]).strip(), date[1].strip() if date else "",
                     html.unescape(re.sub(r"\s+", " ", summary[1])).strip() if summary else ""])
    info = re.search(r'id="document_page_info">\s*([^<]*?)\s*<', page)
    total = re.search(r"\|\s*(\d+)", info[1]) if info else None
    return rows, int(total[1]) if total else 0


def search(base: str, page: str, category: str, year: str) -> tuple[list[list[str]], int]:
    """Tìm theo một lĩnh vực và một năm ("0" là mọi năm). Kết quả chia trang 50 dòng, sang trang bằng postback; chạm
    CAP thì trả luôn trang đầu để bên gọi tìm lại theo năm."""
    choice = {FORM + "drdDocCategory": category, FORM + "drdDocOrg": "0", FORM + "drdDocYear": year,
              FORM + "drdRecordPerPage": str(CAP)}
    data = {**form_state(page), **choice, FORM + "btnSearch": "Tìm kiếm"}
    body = post_page(base, data)
    rows, total = result_rows(body)
    time.sleep(1)
    if total >= CAP:
        return rows, total
    for number in range(2, math.ceil(total / PAGE_ROWS) + 1):
        data = {**form_state(body), **choice, "__EVENTTARGET": FORM + "grvDocument", "__EVENTARGUMENT": f"Page${number}"}
        body = post_page(base, data)
        rows += result_rows(body)[0]
        time.sleep(1)
    return rows, total


def crawl_fields(folder: Path, classids: str, years: str = "") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / "fields-queries.jsonl"
    done = set()
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done.add((row["classid"], row["cat"], row["year"]))
    with log.open("a", encoding="utf-8") as output:
        def write(classid, category, name, year, total, rows):
            output.write(json.dumps({"classid": classid, "cat": category, "name": name, "year": year, "total": total,
                                     "docs": rows}, ensure_ascii=False) + "\n")
            output.flush()

        for classid in classids.split(","):
            base = f"{SITE}/he-thong-van-ban?classid={classid}&mode=1"
            page = post_page(base)
            categories = select_options(page, "drdDocCategory")
            # ô chọn năm có mọi năm từ 1945; --years giới hạn lại để lĩnh vực chạm CAP đỡ tốn request, đổi lại mất văn
            # bản của các năm không tìm
            split_years = years.split(",") if years else [v for v, _ in select_options(page, "drdDocYear")]
            print(f"classid {classid}: {len(categories)} lĩnh vực, {len(split_years)} năm", flush=True)
            for category, name in categories:
                if (classid, category, "0") in done:
                    continue
                try:
                    rows, total = search(base, page, category, "0")
                except (OSError, http.client.HTTPException) as error:
                    print(f"bỏ {classid} {name}: {error}", flush=True)
                    continue
                if total < CAP:
                    write(classid, category, name, "0", total, rows)
                    continue
                for year in split_years:
                    if (classid, category, year) in done:
                        continue
                    try:
                        rows, total = search(base, page, category, year)
                    except (OSError, http.client.HTTPException) as error:
                        print(f"bỏ {classid} {name} {year}: {error}", flush=True)
                        continue
                    write(classid, category, name, year, total, rows)
                    print(f"{classid} {name} {year}: {total}{' (chạm giới hạn)' if total >= CAP else ''}", flush=True)
                # dòng đánh dấu đã tìm xong theo năm, để chạy lại thì bỏ qua cả lĩnh vực
                write(classid, category, name, "0", -1, [])


def merge_fields(folder: Path) -> None:
    """Gộp fields-queries.jsonl theo docid. Một văn bản có thể nằm trong nhiều lĩnh vực, nên "fields" là danh sách."""
    meta = {}
    if (folder / "meta.jsonl").exists():
        for line in (folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            meta[row["docid"]] = row
    docs: dict[str, dict] = {}
    for line in (folder / "fields-queries.jsonl").read_text(encoding="utf-8").splitlines():
        query = json.loads(line)
        for docid, number, date, summary in query["docs"]:
            doc = docs.setdefault(docid, {"docid": docid, "number": number, "date": date, "summary": summary,
                                          "type": (meta.get(docid) or {}).get("type"), "fields": set()})
            doc["summary"] = doc["summary"] or summary or (meta.get(docid) or {}).get("summary", "")
            doc["fields"].add(query["name"])
    with (folder / "fields.jsonl").open("w", encoding="utf-8") as output:
        for doc in docs.values():
            output.write(json.dumps({**doc, "fields": sorted(doc["fields"])}, ensure_ascii=False) + "\n")
    names = {name for doc in docs.values() for name in doc["fields"]}
    in_meta = sum(docid in meta for docid in docs)
    print(f"{len(docs)} văn bản, {len(names)} lĩnh vực, {in_meta}/{len(meta)} văn bản của meta.jsonl có lĩnh vực; "
          f"ghi {folder / 'fields.jsonl'}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["crawl", "ids", "download", "fields"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--limit", type=int, default=600, help="tổng số văn bản muốn có trong meta.jsonl")
    parser.add_argument("--start", type=int, default=220330, help="docid bắt đầu đi lùi, với action ids")
    parser.add_argument("--classids", default=FIELD_CLASSIDS, help="các nhóm văn bản cần tìm, với action fields")
    parser.add_argument("--years", default="", help="action fields: các năm tìm lại khi chạm giới hạn, mặc định mọi năm")
    parser.add_argument("--merge-only", action="store_true", help="action fields: chỉ gộp lại, không gọi ra mạng")
    args = parser.parse_args()
    if args.action == "crawl":
        crawl(args.folder, args.limit)
    elif args.action == "ids":
        crawl_ids(args.folder, args.start, args.limit)
    elif args.action == "fields":
        if not args.merge_only:
            crawl_fields(args.folder, args.classids, args.years)
        merge_fields(args.folder)
    else:
        download(args.folder)


if __name__ == "__main__":
    main()
