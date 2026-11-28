"""Gom văn bản kèm đáp án từ vanban.chinhphu.vn để train và đo tác vụ trích thông tin, phân loại (issue #6).

    python -m scripts.gov_docs crawl datasets/docs --limit 600
    python -m scripts.gov_docs ids datasets/docs --start 220330 --limit 2400
    python -m scripts.gov_docs download datasets/docs

Mỗi văn bản trên trang đó có một trang chi tiết ghi số ký hiệu, ngày ban hành, loại văn bản, cơ quan ban hành, người ký,
trích yếu và link PDF đính kèm. Đáp án do cơ quan nhập trên cổng, có thể sai vài chỗ.

"crawl" đi theo các trang liệt kê, nhưng các trang đó chỉ trả vài trăm văn bản. "ids" đi lùi theo docid từ --start:
docid là số nguyên tăng dần và gần như số nào cũng ứng với một văn bản (thử 20 số liên tiếp ngày 28/11/2026, cả 20 có).

Ghi ra <thư mục>/meta.jsonl (mỗi dòng một văn bản) và <thư mục>/pdf/<docid>.pdf. Chạy lại thì bỏ qua văn bản đã có.
robots.txt của trang cho phép tải; mỗi request cách nhau một giây.
"""
import argparse
import html
import http.client
import json
import re
import time
import urllib.request
from pathlib import Path

SITE = "https://vanban.chinhphu.vn"
FIELDS = {"Số ký hiệu": "number", "Ngày ban hành": "date", "Loại văn bản": "type", "Cơ quan ban hành": "issuer",
          "Người ký": "signer", "Trích yếu": "summary"}
MAX_BYTES = 12 * 1024 ** 2


def get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["crawl", "ids", "download"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--limit", type=int, default=600, help="tổng số văn bản muốn có trong meta.jsonl")
    parser.add_argument("--start", type=int, default=220330, help="docid bắt đầu đi lùi, với action ids")
    args = parser.parse_args()
    if args.action == "crawl":
        crawl(args.folder, args.limit)
    elif args.action == "ids":
        crawl_ids(args.folder, args.start, args.limit)
    else:
        download(args.folder)


if __name__ == "__main__":
    main()
