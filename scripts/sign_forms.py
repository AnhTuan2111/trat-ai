"""Label vùng ký cho trang mẫu biểu chưa ký, làm dữ liệu train cho trat-sign-layout (issue #46).

    python -m scripts.sign_forms pick <out> <thư mục pdf>... --exclude <docid test.json> --per-doc 2 --max 900
    python -m scripts.sign_forms propose <out>                 # dựng lại khung từ pages.jsonl sau khi sửa luật
    python -m scripts.sign_forms apply <out> --review <review.json> --dest <thư mục train>
    python -m scripts.sign_forms apply <out> --review <review.json> --dest <thư mục train> --max-signs 4 --gold-fields \
        --gold datasets/signlayout/gold.jsonl --docs datasets/docs          # nhãn của v5 (issue #49)

pick chọn trang có lời dặn ký hay Nơi nhận kèm số, ngày còn để trống, không có ô ký số, rồi dựng khung đề xuất; người soát
xem ảnh vẽ khung từng trang và ghi trang sai vào review.json ({"drop": ["<docid>-p<trang>", ...]}). apply bỏ các trang đó,
bỏ trang không có hay có hơn --max-signs ô ký (mặc định 2), ghi <dest>/labels.jsonl theo dạng của
scripts.train_signzone. --per-doc 0 lấy mọi trang ứng viên của mỗi văn bản. --gold-fields đặt ô số, ô ngày theo quy ước
của golden dataset (scripts.sign_layout_gold.form_boxes: ô số là chỗ trống trước "/", ô ngày phủ chỗ trống của ngày và
tháng) thay cho ô 12 mm, 8 mm ở dưới. --gold bỏ trang có chữ gần trùng một trang mẫu biểu của golden dataset (mẫu biểu
hay được ban hành lại ở thông tư khác), để golden không chấm trên mẫu model đã thấy.

Khung đề xuất (pixel ở 150 dpi):
- sign: mỗi khối ký ở nửa dưới trang: mốc là lời dặn "(Ký ...)", "(Chữ ký ...)", "... ký, đóng dấu"; không có lời dặn thì
  khối chức danh in hoa cuối trang. Ô rộng 60 mm, ngay dưới mốc, cao tới 25 mm, không chạm dòng chữ kế dưới.
- seal: một phần ba bên trái ô ký (rule_seal), chỉ khi lời dặn có chữ "dấu" hay khối không có lời dặn.
- number: 12 mm ngay sau "Số" ở nửa trái, ngang hay dưới Quốc hiệu.
- date: 8 mm ngay sau "ngày" của dòng ngày còn để trống, ngang hay dưới Quốc hiệu (bỏ dòng "Ban hành kèm theo ... ngày"
  phía trên), không thấy thì dòng ngày để trống sát trên khối ký.
"""
import argparse
import hashlib
import json
import random
import re
import shutil
import unicodedata
from collections import Counter
from pathlib import Path

from trat import pdf_text
from trat.layout_rules import point_after, rows
from trat.signzone import MM, has_widgets, rule_seal


def rows_of(pieces):
    """Chép từ server.playground.rows_of để chạy được trên máy không cài fastapi: gom mẩu thành hàng, tách cột khi cách xa."""
    rows_ = []
    for piece in sorted(pieces, key=lambda q: (q.box[1] + q.box[3]) / 2):
        if rows_:
            last = rows_[-1][-1]
            overlap = min(last.box[3], piece.box[3]) - max(last.box[1], piece.box[1])
            if overlap > 0.5 * min(last.box[3] - last.box[1], piece.box[3] - piece.box[1]):
                rows_[-1].append(piece)
                continue
        rows_.append([piece])
    lines = []
    for row in rows_:
        row.sort(key=lambda q: q.box[0])
        height = max(q.box[3] - q.box[1] for q in row)
        current = [row[0]]
        for a, b in zip(row, row[1:]):
            if b.box[0] - a.box[2] > 3 * height:
                lines.append(current)
                current = []
            current.append(b)
        lines.append(current)
    return lines


def lines_of(page):
    """Như scripts.sign_real.lines_of."""
    lines = []
    for row in rows_of(pdf_text.pieces(page)):
        text = unicodedata.normalize("NFC", " ".join(q.text for q in row)).strip()
        if text:
            box = [min(q.box[0] for q in row), min(q.box[1] for q in row), max(q.box[2] for q in row),
                   max(q.box[3] for q in row)]
            lines.append({"text": text, "box": [round(v, 1) for v in box]})
    return lines

HINT = re.compile(r"\(\s*(?:Ký|ký|KÝ|Chữ ký|chữ ký|Ký số|ký số)(?!\s*(?:hiệu|kết|kèm|quỹ|túc|thác|sinh|gửi))[^)]{0,80}(?:\)|$)|\([^()]{0,40}(?:chữ ký|ký tên)[^()]{0,60}\)|(?:ký|Ký)\s*,?\s*(?:và\s*)?đóng dấu")
RECIPIENTS = re.compile(r"Nơi nhận")
BLANK_NUMBER = re.compile(r"Số\s*:?\s*(?:[\.…_]\s*)+/|Số\s*:?\s*(?:[\.…_]\s*){2,}|Số\s*:?\s*/")
BLANK_DATE = re.compile(r"ngày\s*(?:[\.…_]\s*)+tháng|ngày\s*(?:[\.…_]\s*){2,}", re.I)


def nfc(t):
    return unicodedata.normalize("NFC", t)


def fold(t):
    t = unicodedata.normalize("NFD", t.lower().replace("đ", "d").replace("Đ", "d"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def date_row_ok(text):
    """Dòng ngày ký là "<địa danh>, ngày ... tháng ... năm": phần trước "ngày" ngắn, chưa điền số; loại câu căn cứ
    ("... Nghị định số 05/2021 ngày 25 tháng 01"), dòng "Hôm nay, hồi ... giờ ... ngày", khoảng "từ ngày ... đến ngày"."""
    t = fold(text)
    m = re.search(r"ngay", t)
    if not m:
        return False
    before, after = t[:m.start()], t[m.end():]
    k = after.find("thang")
    return (sum(c.isalpha() for c in before) <= 25 and not re.search(r"hom nay|can cu|gio|\bso\b|(?:tu|den)\s*$", before)
            and not re.search(r"\d", after[:k] if k >= 0 else after[:12]))


def left_chain(r, pieces):
    """rows() cắt hàng ở giữa trang; câu chạy qua giữa trang ("Căn cứ Quyết định số ... | ngày ... tháng") thì lấy lại
    phần bên trái nối liền với hàng r (khe dưới 12 mm; giữa cột cơ quan và cột ngày thường hơn 20 mm), để date_row_ok xét cả câu."""
    same = sorted((p for p in pieces if p.box[2] <= r.box[0] + 1 and
                   min(p.box[3], r.box[3]) - max(p.box[1], r.box[1]) > 0.5 * (r.box[3] - r.box[1])), key=lambda p: -p.box[2])
    out, x = [], r.box[0]
    for p in same:
        if x - p.box[2] < 12 * MM:
            out.insert(0, nfc(p.text))
            x = p.box[0]
    return " ".join(out)


def hint_rows(pieces, width, height):
    """Các hàng chứa lời dặn ký ở nửa dưới trang (y > 25%), mỗi hàng chỉ lấy các mẩu thuộc lời dặn."""
    out = []
    for row in rows_of(pieces):
        text = " ".join(nfc(q.text) for q in row)
        for m in HINT.finditer(text):
            # vị trí ký tự sang mẩu
            pos, part = 0, []
            for q in row:
                a, b = pos, pos + len(nfc(q.text))
                if b > m.start() and a < m.end():
                    part.append(q)
                pos = b + 1
            if not part:
                continue
            paren = m.group(0).lstrip().startswith("(")
            # "(ký" ở cuối hàng mà phần sau nằm ở hàng dưới ("(ký" / "hiệu viết tắt ..."): không đủ chữ để biết là lời dặn
            if paren and not m.group(0).rstrip().endswith(")") and len(
                    re.sub(r"^\(\s*(?:chữ\s*)?ký(?:\s*số)?", "", m.group(0).strip(), flags=re.I).strip()) < 3:
                continue
            # lời dặn không ngoặc ("Người có thẩm quyền ký, đóng dấu") chỉ tin khi cả hàng ngắn, không mở bằng số chú
            # thích, nằm lệch phải như khối ký; có ngoặc thì bỏ hàng dài (lời dặn nằm trong câu văn)
            if paren and len(text) > 110:
                continue
            # lời dặn có ngoặc nằm giữa câu văn ("... định dạng pdf (ký, đóng dấu trực tiếp hoặc"): trước "(" là chữ của
            # câu đang chạy, dài hơn một chức danh ngắn
            before = text[:m.start()].rstrip()
            # lời dặn trích trong câu văn sửa đổi ("Thay cụm từ "Người được điều tra (Ký và ghi rõ họ tên)" thành ..."):
            # ngay sau dấu đóng ngoặc là dấu ngoặc kép
            if paren and re.match(r"\s*[\"”“]", text[m.end():]):
                continue
            # sau dấu đóng ngoặc còn câu văn chạy tiếp ("(ký tên, đóng dấu) để làm căn cứ chứng từ ..."): lời dặn nằm
            # trong đoạn văn; lời dặn thật đứng cuối hàng hay cạnh một lời dặn khác
            after = re.sub(r"\([^()]*\)?", "", text[m.end():])
            if paren and sum(c.isalpha() for c in after) >= 12:
                continue
            if paren and len(before) > 30 and before[-1:].isalnum():
                continue
            if not paren:
                if len(text) > 45 or text.rstrip().endswith((";", ".")) or re.match(r"\s*[\(\[]?\d|\s*-", text) or row[0].box[0] < 0.3 * width:
                    continue
                part = row
            box = [min(q.box[0] for q in part), min(q.box[1] for q in part), max(q.box[2] for q in part),
                   max(q.box[3] for q in part)]
            if box[1] > 0.06 * height:
                out.append({"box": box, "text": m.group(0)})
    return out


def sign_box(cx, bottom, lines, width, height=10**9, with_text=False):
    # dòng ghi chú ngay sát dưới lời dặn ("Xác nhận bằng dấu hoặc chữ ký số", nửa sau của lời dặn xuống dòng) tính vào
    # khối, để ô ký nằm dưới nó
    grown, absorbed = True, []
    while grown:
        grown = False
        for l in lines:
            lh = l["box"][3] - l["box"][1]
            if (-0.5 * lh <= l["box"][1] - bottom < 0.8 * lh and abs((l["box"][0] + l["box"][2]) / 2 - cx) < 25 * MM
                    and len(l["text"]) < 70 and not re.match(r"\(?\s*họ và tên", l["text"], re.I)
                    and l["box"][3] > bottom):
                bottom, grown = l["box"][3], True
                absorbed.append(l["text"])
    below = [l for l in lines if l["box"][1] > bottom + 1 and l["box"][1] < bottom + 45 * MM
             and l["box"][0] - 5 <= cx <= l["box"][2] + 5]
    limit = min(l["box"][1] for l in below) - 1 * MM if below else bottom + 28 * MM
    w, h = 60 * MM, min(25 * MM, max(12 * MM, limit - bottom - 2 * MM))
    x = min(max(cx - w / 2, 0), width - w)
    box = [round(x, 1), round(bottom + 1.5 * MM, 1), round(x + w, 1), round(min(bottom + 1.5 * MM + h, height - 2), 1)]
    return (box, " ".join(absorbed)) if with_text else box


def title_block(lines, width, height):
    titles = [l for l in lines if l["box"][0] > 0.35 * width and sum(c.isalpha() for c in l["text"]) >= 2
              and l["text"].upper() == l["text"] and l["box"][1] > 0.3 * height]
    if not titles:
        return None
    block = [titles[-1]]
    for line in reversed(titles[:-1]):
        if block[0]["box"][1] - line["box"][3] < 1.5 * (line["box"][3] - line["box"][1]):
            block.insert(0, line)
        else:
            break
    return block


def propose(page, width, height):
    pieces = pdf_text.pieces(page)
    lines = lines_of(page)
    boxes = []
    # lớp text hỏng (phông nhúng mã riêng, chữ thành ký tự điều khiển): luật đọc chữ sót ô ngày, ô số, bỏ trang
    chars = "".join(p.text for p in pieces)
    if chars and sum(ord(c) < 32 and c not in "\t\n\r" for c in chars) > 0.02 * len(chars):
        return [], lines
    hints = hint_rows(pieces, width, height)
    # gộp lời dặn trên cùng khối (lời dặn xuống hai dòng): giữ dòng dưới cùng của mỗi cụm theo cột
    hints.sort(key=lambda h: (h["box"][1]))
    merged = []
    for h in hints:
        cx = (h["box"][0] + h["box"][2]) / 2
        same = [m for m in merged if abs((m["box"][0] + m["box"][2]) / 2 - cx) < 40 * MM
                and -0.5 * (h["box"][3] - h["box"][1]) <= h["box"][1] - m["box"][3] < 6 * MM]
        if same:
            m = same[-1]
            m["box"] = [min(m["box"][0], h["box"][0]), m["box"][1], max(m["box"][2], h["box"][2]), h["box"][3]]
            m["text"] += " " + h["text"]
        else:
            merged.append(dict(h))
    centers = sorted(((h["box"][0] + h["box"][2]) / 2, h["box"][1]) for h in merged)
    if any(abs(a[0] - b[0]) < 62 * MM and abs(a[1] - b[1]) < 10 * MM for a, b in zip(centers, centers[1:])):
        return [], lines  # hai khối ký sát nhau trên một hàng: ô 60 mm chồng lên nhau, không rõ ranh giới, bỏ trang
    for h in merged:
        cx = (h["box"][0] + h["box"][2]) / 2
        # lời dặn xuống dòng ("(Chữ ký của người có thẩm quyền," / "dấu/chữ ký số ...)"): chữ "dấu" có thể nằm ở dòng
        # sign_box gom thêm
        sign, more = sign_box(cx, h["box"][3], lines, width, height, with_text=True)
        bottom = sign[1] - 1.5 * MM  # đáy lời dặn sau khi gom dòng nối tiếp
        if any(
                -1 <= l["box"][1] - bottom < 10 * MM and re.match(r"\(?\s*họ và tên", l["text"], re.I)
                and abs((l["box"][0] + l["box"][2]) / 2 - cx) < 30 * MM for l in lines):
            # dòng "Họ và tên" sát dưới lời dặn ("Chữ ký, đóng dấu", hay "(Chữ ký của người có thẩm quyền, ...)" rồi
            # "Họ và tên" ngay dòng sau): không có khoảng trống để ký, ô ký không rõ, bỏ trang
            return [], lines
        boxes.append({"label": "sign", "box": sign, "source": "proposal"})
        if "dấu" in h["text"] or re.search(r"(?:^|[\s,/])dấu", more):
            boxes.append({"label": "seal", "box": [round(v, 1) for v in rule_seal(sign)], "source": "proposal"})
    if not merged:
        block = title_block(lines, width, height)
        # khối chức danh không lời dặn chỉ tin khi cạnh nó, bên trái, có "Nơi nhận" (khối ký cuối văn bản); không thì dễ
        # bắt nhầm đề mục in hoa giữa trang ("ĐIỀU KHOẢN THI HÀNH")
        if block and not any(re.match(r"\s*nơi nhận", l["text"], re.I) and l["box"][2] < block[0]["box"][0]
                             and block[0]["box"][1] - 10 * MM < l["box"][1] < block[-1]["box"][3] + 15 * MM for l in lines):
            block = None
        if block:
            cx = (min(l["box"][0] for l in block) + max(l["box"][2] for l in block)) / 2
            sign = sign_box(cx, max(l["box"][3] for l in block), lines, width, height)
            boxes += [{"label": "sign", "box": sign, "source": "proposal"},
                      {"label": "seal", "box": [round(v, 1) for v in rule_seal(sign)], "source": "proposal"}]
    # số, ngày
    hdr = rows([p for p in pieces if p.box[1] < 0.4 * height], width)
    anchor = next((r for r in hdr if "conghoaxahoi" in r.text.replace(" ", "")
                   or "chunghiavietnam" in r.text.replace(" ", "")), None)
    if anchor is not None:
        for r in hdr:
            if not (anchor.box[1] - 3 * MM <= r.box[1] < anchor.box[3] + 0.12 * height):
                continue
            on_left = (r.box[0] + r.box[2]) / 2 < width / 2
            if (on_left and not any(b["label"] == "number" for b in boxes)
                    and re.match(r"\s*s[o0]\s*(?::|[;.]?\s*(?=[/\d.…_]|$))", r.text)):
                x, _, _ = point_after(r, r"s[o0]\s*[:;.]?")
                boxes.append({"label": "number", "box": [round(x, 1), round(r.box[1], 1), round(x + 12 * MM, 1),
                                                          round(r.box[3], 1)], "source": "proposal"})
            if (not r.text.lstrip().startswith("so") and not any(b["label"] == "date" for b in boxes) and "ngay" in r.text
                    and not re.search(r"(?:tu|den)\s*ngay", r.text) and date_row_ok(left_chain(r, pieces) + " " + r.text)
                    and (r.box[0] + r.box[2]) / 2 > 0.35 * width
                    and "thang" in r.text and r.box[1] > anchor.box[1]):
                x, _, _ = point_after(r, r"ngay")
                boxes.append({"label": "date", "box": [round(x, 1), round(r.box[1], 1), round(x + 8 * MM, 1),
                                                        round(r.box[3], 1)], "source": "proposal"})
    if anchor is not None and not any(b["label"] == "date" for b in boxes):
        # dòng ngày nằm giữa trang bị rows() cắt đôi ở giữa ("..., ngày" bên trái, "tháng ... năm" bên phải): gom cả hàng
        for r in rows([p for p in pieces if p.box[1] < 0.4 * height], 10 ** 9):
            if (anchor.box[1] < r.box[1] < anchor.box[3] + 0.12 * height and "ngay" in r.text and "thang" in r.text
                    and not re.search(r"(?:tu|den)\s*ngay", r.text) and date_row_ok(r.text)):
                x, _, _ = point_after(r, r"ngay")
                if x > 0.3 * width:
                    boxes.append({"label": "date", "box": [round(x, 1), round(r.box[1], 1), round(x + 8 * MM, 1),
                                                            round(r.box[3], 1)], "source": "proposal"})
                    break
    signs = [b["box"] for b in boxes if b["label"] == "sign"]
    if not any(b["label"] == "date" for b in boxes) and len(signs) == 1:  # nhiều người ký thì ngày của ai không rõ
        for r in rows(pieces, width):
            text = " ".join(nfc(q.text) for q in r.pieces)
            if (BLANK_DATE.search(text) and not re.search(r"(?:từ|đến)\s*ngày", text, re.I) and date_row_ok(text) and len(re.sub(r"[\s.…_]+", " ", text)) <= 70 and re.search("năm", text, re.I) and signs and any(0 < s[1] - r.box[3] < 30 * MM and
                                                         abs((r.box[0] + r.box[2]) / 2 - (s[0] + s[2]) / 2) < 50 * MM
                                                         for s in signs)):
                x, _, _ = point_after(r, r"ngay")
                boxes.append({"label": "date", "box": [round(x, 1), round(r.box[1], 1), round(x + 8 * MM, 1),
                                                        round(r.box[3], 1)], "source": "proposal"})
                break
    return boxes, lines


def wanted(text):
    return (len(text) > 150 and (HINT.search(text) or (RECIPIENTS.search(text) and
                                                         (BLANK_NUMBER.search(text) or BLANK_DATE.search(text)))))


def cmd_pick(a):
    exclude = set(json.loads(Path(a.exclude).read_text(encoding="utf-8")))
    rng = random.Random(a.seed)
    out = Path(a.out)
    (out / "img").mkdir(parents=True, exist_ok=True)
    pdfs = sorted(p for d in a.dirs for p in Path(d).glob("*.pdf") if p.stem not in exclude)
    rng.shuffle(pdfs)
    done = set()
    rows_path = out / "pages.jsonl"
    if rows_path.exists():
        done = {json.loads(l)["docid"] for l in rows_path.read_text(encoding="utf-8").splitlines() if l.strip()}
    n = len(rows_path.read_text(encoding="utf-8").splitlines()) if rows_path.exists() else 0
    seen = 0
    with open(rows_path, "a", encoding="utf-8") as f:
        for path in pdfs:
            if n >= a.max:
                break
            seen += 1
            if path.stem in done:
                continue
            try:
                pdf = pdf_text.open_pdf(path)
            except Exception:
                continue
            try:
                hits = []
                for i in range(len(pdf)):
                    text = nfc(pdf[i].get_textpage().get_text_range())
                    if wanted(text) and not has_widgets(pdf[i]):
                        hits.append(i)
                for i in sorted(rng.sample(hits, min(a.per_doc, len(hits))) if a.per_doc else hits):
                    page = pdf[i]
                    image = page.render(scale=pdf_text.DPI / 72).to_pil().convert("RGB")
                    w, h = image.size
                    boxes, lines = propose(page, w, h)
                    if not any(b["label"] == "sign" for b in boxes):
                        continue
                    name = f"img/{path.stem}-p{i + 1}.png"
                    image.save(out / name)
                    split = "val" if int(hashlib.md5(path.stem.encode()).hexdigest(), 16) % 12 == 0 else "train"
                    row = {"image": name, "docid": path.stem, "page": i + 1, "pages": len(pdf), "split": split,
                           "text": True, "size": [w, h], "boxes": boxes, "skip": [], "lines": lines,
                           "pdf": str(path)}
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    n += 1
            except Exception as e:
                print("lỗi", path.stem, e, flush=True)
            finally:
                pdf.close()
            if seen % 200 == 0:
                print(seen, "văn bản,", n, "trang", flush=True)
    print("xong:", seen, "văn bản,", n, "trang", flush=True)


def cmd_propose(a):
    out = Path(a.out)
    path = out / "pages.jsonl"
    rows_ = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    path = out / "proposed.jsonl"  # ghi ra tệp khác vì pick có thể vẫn đang nối thêm vào pages.jsonl
    for r in rows_:
        pdf = pdf_text.open_pdf(r["pdf"])
        r["boxes"], r["lines"] = propose(pdf[r["page"] - 1], *r["size"])
        pdf.close()
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows_), encoding="utf-8")
    print("dựng lại", len(rows_))


def shingles(text: str) -> set:
    words = fold(text).split()
    return {" ".join(words[i:i + 5]) for i in range(max(len(words) - 4, 0))}


def gold_pages(gold: Path, docs: Path) -> list[set]:
    """Tập 5-gram chữ của các trang mẫu biểu trong golden dataset (mục có đuôi -p<trang>), lấy từ PDF gốc."""
    out = []
    for line in gold.read_text(encoding="utf-8").splitlines():
        x = json.loads(line) if line.strip() else None
        m = re.search(r"-p(\d+)$", x["id"]) if x else None
        if not m or not (docs / "pdf" / f"{x['docid']}.pdf").exists():
            continue
        pdf = pdf_text.open_pdf(docs / "pdf" / f"{x['docid']}.pdf")
        try:
            out.append(shingles(pdf[int(m.group(1)) - 1].get_textpage().get_text_range()))
        finally:
            pdf.close()
    return [g for g in out if g]


def cmd_apply(a):
    out = Path(a.out)
    drop = set(json.loads(Path(a.review).read_text(encoding="utf-8"))["drop"])
    dest = Path(a.dest)
    (dest / "img").mkdir(parents=True, exist_ok=True)
    golds = gold_pages(Path(a.gold), Path(a.docs)) if a.gold else []
    kept, why = [], Counter()
    for line in (out / "proposed.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if f'{r["docid"]}-p{r["page"]}' in drop:
            why["drop"] += 1
            continue
        if a.gold_fields or golds:
            from scripts.sign_layout_gold import form_boxes
            pdf = pdf_text.open_pdf(r["pdf"])
            try:
                page = pdf[r["page"] - 1]
                text = page.get_textpage().get_text_range()
                if a.gold_fields:
                    r["boxes"] = form_boxes(page, *r["size"])
            finally:
                pdf.close()
            mine = shingles(text)
            if golds and mine and max(len(mine & g) / len(mine | g) for g in golds) > 0.5:
                why["gần trùng golden"] += 1
                continue
        signs = sum(b["label"] == "sign" for b in r["boxes"])
        if not 1 <= signs <= a.max_signs:
            why[f"signs={signs}"] += 1
            continue
        r = {k: v for k, v in r.items() if k not in ("lines", "pdf")}
        r["skip"] = []
        shutil.copy2(out / r["image"], dest / r["image"])
        kept.append(r)
    (dest / "labels.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept), encoding="utf-8")
    print(len(kept), dict(why), Counter(r["split"] for r in kept), Counter(b["label"] for r in kept for b in r["boxes"]),
          Counter(sum(b["label"] == "sign" for b in r["boxes"]) for r in kept))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd")
    p.add_argument("out")
    p.add_argument("dirs", nargs="*")
    p.add_argument("--exclude")
    p.add_argument("--per-doc", type=int, default=2)
    p.add_argument("--max", type=int, default=900)
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--review")
    p.add_argument("--dest")
    p.add_argument("--max-signs", type=int, default=2)
    p.add_argument("--gold-fields", action="store_true")
    p.add_argument("--gold")
    p.add_argument("--docs", default="datasets/docs")
    a = p.parse_args()
    {"pick": cmd_pick, "propose": cmd_propose, "apply": cmd_apply}[a.cmd](a)


if __name__ == "__main__":
    main()
