"""Trát là một provider nói chuẩn API của OpenAI; mỗi tác vụ là một model trat-* (issue #8, docs/vision.md).

Hệ thống quản lý văn bản thêm Trát làm một kết nối model (base URL, API key là TRAT_API_TOKEN), rồi chọn model trat-*
cho tác vụ nào đã đủ tốt. Với mỗi tác vụ, hệ thống gửi:
    tin nhắn system   luật an toàn, hướng dẫn của tác vụ, ngày hôm nay; Trát không đọc phần này
    tin nhắn user     dữ liệu JSON giữa <du_lieu> và </du_lieu>, mô tả khuôn JSON phải trả, ảnh trang dạng base64
và đọc JSON trong choices[0].message.content theo khuôn của tác vụ. Trường Trát chưa làm được thì trả null.

    trat-ocr          OCR cả trang cho từng ảnh (PP-OCRv6 det, VietOCR của bản đang chạy)
    trat-sign-layout  luật bố cục trên các dòng hệ thống gửi kèm: dòng số, dòng ngày, "./.", "Nơi nhận", khối chữ ký;
                      thêm vùng ký theo phần trăm trang từ model tìm vùng ký và bộ chấm dòng ký nháy (trat/signlayout.py),
                      và chỗ ghi số, ngày kèm gợi ý thể thức (trat/fill.py, trường fill)
    trat-extract      BamiBERT lấy số ký hiệu, ngày, trích yếu, người ký và phân loại loại văn bản (trat/docmodel.py)
    trat-classify     BamiBERT phân loại loại văn bản trên trích yếu và dự thảo; e5-small gợi ý lĩnh vực trong danh sách
                      của cơ quan (trat/fieldmodel.py)
    trat-related      cross-encoder bge-reranker-v2-m3 đã fine-tune chọn trong các ứng viên hệ thống gửi những văn bản cùng
                      vụ việc, cùng chủ đề cụ thể với văn bản đang xem (trat/relatedmodel.py)
    trat-route        bi-encoder e5-base đã fine-tune xếp các đơn vị, cán bộ hệ thống gửi theo mức khớp chức năng nhiệm vụ
                      với văn bản đến, gợi ý nơi chủ trì và phối hợp (trat/route.py, trat/routemodel.py)
    trat-search       luật đổi câu hỏi tra cứu tự nhiên thành bộ lọc theo danh sách tiêu chí hệ thống gửi (trat/search.py)
    trat-summary      câu mở và việc cần làm, thời hạn tách bằng luật; Gemma 4 E2B viết nội dung chính và ý chính
                      (trat/summary.py)
    trat-draft        tách ý chính người soạn đưa, Gemma 4 E2B viết mỗi ý một đoạn, đoạn lệch ý gốc thì dùng câu của người soạn
                      (trat/draft.py)
    trat-retention    cross-encoder của trat-related chọn mục thời hạn lưu trữ chuyên môn, không đủ gần thì chọn mục chung
                      theo hình thức văn bản (trat/retention.py)
    trat-form         tờ khai hoạt động báo chí thì e5-small gắn nhãn từng trường (trat/formmodel.py); biểu mẫu khác thì Gemma 4
                      E2B qua llama.cpp điền theo khuôn response_format client gửi (server/llm.py)
    trat-chat         Gemma 4 E2B qua llama.cpp trả lời câu hỏi hay trả tool_calls theo tools client gửi (server/llm.py)

Model nào chạy phiên bản nào đọc từ model/releases.json (server/releases.py). Mỗi request ghi một dòng vào bảng
api_calls (giờ, key, model, thời gian, mã lỗi; không ghi nội dung) để trang Model hiện số liệu thật.
"""
import base64
import hashlib
import io
import itertools
import json
import re
import threading
import time
import traceback
import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from PIL import Image

from trat import fill as filling
from trat import HOME, papers, passport
from trat.docmodel import ABSTRACT_DIR, FIELDS_DIR, TYPE_DIR, DocModels, fold, signing_part, to_date
from trat.fieldmodel import FIELD_DIR, FieldModel, name_hits, words
from trat.formmodel import FormModel, fill, people_only, source, supports
from trat.heading import abstract_by_rule, complete_abstract, fix_abstract, org_from_symbol, org_names, signer_title, strip_stamp, whole_name
from trat.layout_rules import Piece
from trat.relatedmodel import RELATED_DIR, RelatedModel, choose, doc_text
from trat import draft as drafting, retention as retaining, summary as summarizing
from trat.routemodel import ROUTE_DIR, RouteModel
from trat.route import ROUTE_MAX_SCORED, candidate_text, choose as choose_route, doc_text as route_doc_text
from trat.threads import full_threads
from trat.search import parse as parse_search, words as fold_words
from trat.signlayout import SCANNED_KINDS, ZoneModels, page_number
from trat.signlayout import zones as find_zones
from trat.textlines import to_lines

from . import access, calls, llm, models, releases, store, upstream
from .pagecache import PageCache

router = APIRouter(prefix="/v1")
SHARED = {("trat-chat", "lora")}  # phần model được tải qua API
MODELS = {
    "trat-ocr": "Đọc chữ trang quét",
    "trat-extract": "Trích thông tin văn bản đến",
    "trat-classify": "Gợi ý phân loại văn bản đi",
    "trat-sign-layout": "Gợi ý vị trí ký, đóng dấu",
    "trat-related": "Gợi ý văn bản liên quan",
    "trat-search": "Hiểu câu hỏi tra cứu",
    "trat-route": "Gợi ý nơi xử lý văn bản đến",
    "trat-summary": "Tóm tắt văn bản, tách việc cần làm",
    "trat-draft": "Gợi ý nội dung văn bản đi",
    "trat-retention": "Gợi ý thời hạn lưu trữ",
    "trat-form": "Điền các trường của biểu mẫu",
    "trat-chat": "Trả lời câu hỏi, gọi công cụ của client",
}
# các bước bên trong mỗi model, hiện ở trang Model và trang Docs của web: giữ thuật ngữ kỹ thuật, nhưng mỗi bước nói rõ
# nó làm gì để người đọc lần đầu cũng hiểu (issue #39)
PIPELINES = {
    "trat-ocr": ["Tìm khung từng dòng chữ trên ảnh trang bằng PP-OCRv6_small_det, model tìm dòng chữ của PaddleOCR.",
                 "Dòng nghiêng hơn 10 độ, như dấu HỎA TỐC đóng chéo, được xoay thẳng trước khi đọc.",
                 "Một model nhỏ tự train đọc mọi dòng trước. Dòng nào nó không chắc thì VietOCR (kiểu vgg_seq2seq), đã train thêm trên "
                 "chữ văn bản hành chính, đọc lại; bản quét rõ thì phần lớn số dòng chỉ cần model nhỏ.",
                 "Ghép các dòng cùng hàng thành văn bản theo thứ tự trên trang; hai cột nằm cùng một hàng, như tên cơ "
                 "quan và quốc hiệu, nối bằng dấu “ | ”."],
    "trat-extract": ["BamiBERT bản đã train để trích thông tin đọc khoảng 896 token đầu văn bản (token là mẩu chữ model "
                     "đọc, một từ thường là một hai token) và đoạn quanh chữ ký, rồi đánh dấu số ký hiệu, ngày ban hành, "
                     "trích yếu, người ký.",
                     "Cơ quan ban hành và cơ quan chủ quản lấy theo luật: các dòng in hoa ở cột trái phần đầu văn bản. "
                     "Chức vụ người ký là dòng in hoa ngay trên họ tên người ký; dấu che mất dòng ấy thì suy từ dòng ký thay (KT. THỦ TƯỚNG "
                     "thì người ký là Phó Thủ tướng). BamiBERT bỏ trống trích yếu thì đọc các dòng dưới tên loại hay sau chữ “V/v”.",
                     "Loại văn bản: có dòng tên loại nằm trong danh mục thì lấy dòng đó; có dòng “V/v” thì là Công văn; "
                     "không có cả hai thì BamiBERT bản đã train để phân loại tự chọn.",
                     "Độ khẩn, độ mật lấy từ dấu in hoa, như KHẨN hay MẬT, trong 20 dòng đầu.",
                     "Phần nào có độ tin cậy dưới 0,5 thì trả null, vì gợi ý sai tốn công người sửa hơn là để trống."],
    "trat-classify": ["Loại văn bản: trích yếu mở đầu bằng tên một loại trong danh mục, như “Quyết định ban hành quy "
                      "chế”, thì lấy loại đó.",
                      "Văn bản chưa có dự thảo: trích yếu bắt đầu bằng “V/v” là Công văn; còn lại BamiBERT bản chỉ đọc "
                      "trích yếu chọn loại, độ tin cậy dưới ngưỡng thì trả null.",
                      "Văn bản đã có dự thảo: lấy dòng tên loại trong dự thảo, không có thì BamiBERT đọc cả dự thảo để "
                      "chọn.",
                      "Lĩnh vực: trích yếu chứa nguyên một tên trong danh sách lĩnh vực của cơ quan thì lấy tên đó; không "
                      "thì e5-small so nghĩa trích yếu với từng tên và chọn tên gần nghĩa nhất, độ giống (cosine) dưới "
                      "ngưỡng thì trả null.",
                      "Độ khẩn, độ mật lấy từ dấu in hoa trong 20 dòng đầu."],
    "trat-sign-layout": ["Dòng số và dòng ngày tìm theo luật thể thức của Nghị định 30/2020/NĐ-CP, trong 35% phía trên "
                         "trang đầu.",
                         "Dấu “./.”, dòng “Nơi nhận” và khối chữ ký ở cột phải cũng tìm theo luật; họ tên khớp danh sách "
                         "người ký hệ thống gửi thì trỏ tới người đó.",
                         "ConvNeXt-Tiny cộng đầu DETR, một kiểu model tìm vật trên ảnh, nhìn ảnh từng trang và khoanh vùng "
                         "đặt chữ ký, con dấu, ô số, ô ngày, dòng Kèm theo; bản scan dùng các vùng này cho trường scanned.",
                         "Ký nháy: chấm điểm từng dòng trên trang có lớp text, chọn dòng điểm cao nhất và đặt ô ngay cuối "
                         "dòng đó.",
                         "Ghi số, ngày: lấy ô số, ô ngày của trang đầu, cắt lại theo chữ “Số:”, “/”, “ngày”, “năm” in sẵn, đọc "
                         "chữ đang có (bản scan thì OCR quanh ô), dựng chữ sẽ ghi với số 0 theo Nghị định 30 và gợi ý chỗ "
                         "lệch thể thức. Văn bản không có dòng số hay dòng ngày thì đặt cả dòng ở chỗ Nghị định 30 quy "
                         "định để người dùng kéo tới chỗ cần ghi."],
    "trat-related": ["Hệ thống tự tìm văn bản được nhắc số ký hiệu; phần còn lại nó gửi tới 12 ứng viên có trích yếu "
                     "giống văn bản đang xem nhất, và Trát chọn trong số đó.",
                     "Cross-encoder bge-reranker-v2-m3 bản đã train đọc trích yếu và cơ quan của văn bản đang xem cùng "
                     "với từng ứng viên trong một lượt, rồi cho điểm 0-1 mức cùng vụ việc, cùng chủ đề cụ thể. Đọc chung "
                     "một lượt nên model tách được hai văn bản chỉ giống chữ với hai văn bản cùng một việc.",
                     "Chọn tối đa 5 ứng viên có điểm từ ngưỡng trở lên, điểm cao đứng trước; ngưỡng chọn trên tập val "
                     "gắn tay, ghi trong report.json của model.",
                     "Loại quan hệ: văn bản đang xem nhắc số ký hiệu của ứng viên sau chữ “trả lời”, “thay thế”, "
                     "“sửa đổi”, “bổ sung” hay “căn cứ” thì lấy loại tương ứng; còn lại là RELATED."],
    "trat-search": ["Không dùng model học máy: hệ thống chỉ chờ tác vụ này 15 giây, language model chạy CPU không kịp, "
                    "nên Trát dùng luật và trả lời trong vài mili giây.",
                    "Tìm các đoạn có nghĩa lọc: ngày (cả “tháng trước”, “quý 3”, “7 ngày qua”, tính theo today hệ thống "
                    "gửi), số ký hiệu, người ký (“do ... ký”), cơ quan (sau “của”, “từ”, “gửi”, “trả lời”), đơn vị và "
                    "loại văn bản, độ khẩn khớp danh mục trong criteria.",
                    "Loại sổ văn bản lấy từ chữ quanh đó: “đến”, “nhận được” là văn bản đến; “đi”, “gửi”, “soạn” là văn "
                    "bản đi; “nội bộ” đứng sau tên loại là văn bản nội bộ; không rõ thì null.",
                    "Phần còn lại bỏ từ đệm (“tìm”, “các”, “về”...) thành từ khoá; có “nhắc đến”, “có nội dung”, “có chữ” "
                    "thì tìm trong toàn văn. Tên cơ quan, người ký, từ khoá cắt từ câu gốc, giữ cách người hỏi viết."],
    "trat-route": ["Hệ thống gửi văn bản đến cùng các đơn vị hay cán bộ người dùng đang chọn ở bước phân phối, giao "
                   "việc; mỗi ứng viên kèm chức năng nhiệm vụ do quản trị cơ quan khai.",
                   "Bi-encoder e5-base đã fine-tune biến văn bản (loại, cơ quan gửi, trích yếu) và tên, chức năng nhiệm "
                   "vụ của từng ứng viên thành vector rồi so; vector của ứng viên giữ lại cho lần sau, nên mỗi văn bản "
                   "chỉ tốn khoảng 0,06 giây trên CPU.",
                   "Trả ba ứng viên điểm cao nhất: mục đầu là chủ trì, hai mục sau là phối hợp. Hơn 40 ứng viên thì "
                   "giữ 40 ứng viên có nhiều chữ chung với văn bản nhất trước khi chấm, để kịp 20 giây hệ thống chờ."],
    "trat-summary": ["Câu mở (loại, số, ngày, cơ quan, trích yếu) dựng từ dữ liệu hệ thống gửi, không qua model.",
                     "Việc cần làm và thời hạn tách bằng luật: phần giao việc của văn bản chỉ đạo chia mục “1.”, “a)”, "
                     "“-”, mỗi mục mở bằng cơ quan thực hiện; thời hạn là ngày đứng sau “trước ngày”, “chậm nhất”. Lời "
                     "việc lấy nguyên chữ của văn bản, nên không có ngày bịa.",
                     "Gemma 4 E2B đọc bản rút gọn khoảng 4.000 ký tự (đầu văn bản cộng các đoạn có lời giao việc) rồi viết "
                     "một hai câu nội dung chính và tối đa bốn ý chính, khoảng 150-210 token, để kịp 60 giây hệ thống chờ."],
    "trat-draft": ["Tách ý chính người soạn đưa thành từng ý; câu mở và dàn ý dựng theo loại văn bản, trích yếu.",
                   "Gemma 4 E2B viết mỗi ý một đoạn văn hành chính. Đoạn nào thiếu ngày, con số, tên riêng của ý gốc hay nhắc cơ quan "
                   "ý ấy không nói thì bỏ, dùng luôn câu của người soạn.",
                   "Người soạn không đưa ý chính thì Gemma viết cả bài theo trích yếu và văn bản tham khảo đầu tiên.",
                   "Thông tin model để trong ngoặc vuông mà người soạn đã ghi trong ý chính thì được điền thẳng vào."],
    "trat-retention": ["Cross-encoder của trat-related chấm từng mục chuyên môn của Bảng thời hạn lưu trữ với trích yếu, "
                       "trộn nửa nửa với điểm trùng từ có trọng số IDF; dùng chung model nên không tốn thêm RAM.",
                       "Mục cao nhất đạt 0,5 thì chọn. Không mục nào đạt thì chọn mục chung theo hình thức văn bản: quy "
                       "phạm, thông báo kết luận, công văn trao đổi, báo cáo, gửi để biết."],
    "trat-form": ["Tờ khai hoạt động báo chí: multilingual-e5-small đã train đánh dấu trong chữ của tờ khai đoạn nào là họ tên, ngày "
                  "sinh, số hộ chiếu... và chỗ bắt đầu thông tin của từng người, rồi xếp vào khuôn JSON client gửi. Mỗi tờ mất dưới một "
                  "giây, giá trị là chữ cắt ra từ tờ khai nên không bịa được.",
                  "Trang hộ chiếu gửi lên với cùng khuôn: đọc hai dòng mã máy, kiểm tra bằng số kiểm tra của chuẩn ICAO 9303, rồi lấy họ "
                  "tên, quốc tịch, ngày cấp ở chữ in dưới các nhãn.",
                  "Biểu mẫu khác: Gemma 4 E2B, một language model đọc hiểu tiếng Việt, đọc chữ của biểu mẫu mà client gửi trong tin "
                  "nhắn user và điền các trường client mô tả.",
                  "Client nói khuôn JSON cần điền bằng response_format của chuẩn API OpenAI; llama.cpp dựng grammar từ "
                  "khuôn ấy rồi chỉ cho model sinh token hợp lệ, nên câu trả lời không hỏng khuôn và không điền được "
                  "mã ngoài danh sách client liệt kê trong enum.",
                  "Trường biểu mẫu bỏ trống thì model trả null, không đoán.",
                  "Khuôn trường do client gửi, không nằm trong model."],
    "trat-chat": ["Gemma 4 E2B đọc câu hỏi của người dùng cùng danh sách công cụ client mô tả trong tools, theo chuẩn "
                  "API OpenAI. Một adapter LoRA đã train dạy nó gọi công cụ ngay, không viết đoạn suy nghĩ dài trước đó.",
                  "Phần mô tả công cụ được đọc trước lúc khởi động và giữ trong bộ đệm, nên câu hỏi đầu tiên cũng nhanh.",
                  "Cần dữ liệu của client thì model trả về tool_calls chứ không trả lời ngay; client chạy công cụ, gửi "
                  "kết quả vào messages rồi hỏi tiếp lượt sau. Vòng lặp ấy nằm ở client, Trát chỉ chuyển tiếp.",
                  "Client gửi stream true thì Trát chuyển tiếp từng mẩu SSE của llama.cpp, nên chữ hiện dần trên màn "
                  "hình người dùng.",
                  "Luật trả lời (được nói gì, xưng hô ra sao) do client đặt ở tin nhắn system; Trát tự ghép vào câu hỏi đầu tiên, vì để "
                  "riêng thì Gemma hay quên gọi công cụ."],
}
DATA = re.compile(r"<du_lieu>\s*(.*?)\s*</du_lieu>", re.S)
docs = DocModels()
pages_read = PageCache()
zone_models = ZoneModels()
ZONES_PATH = HOME / "model" / "signzone"
field_model = FieldModel()
related_model = RelatedModel()
route_model = RouteModel()
form_model = FormModel()
# đoạn model lấy ra có độ tin cậy dưới mức này thì không gợi ý: gợi ý sai tốn công người sửa hơn là để trống
MIN_CONFIDENCE = 0.5
engine = None  # server/main.py gán Engine vào đây, để trang Chạy thử và /v1 dùng chung model đã nạp


ERROR_TYPES = {400: "invalid_request_error", 401: "invalid_api_key", 403: "permission_error", 404: "invalid_request_error",
               429: "rate_limit_error"}


def error(status: int, message: str) -> JSONResponse:
    """Lỗi theo khuôn của API OpenAI, để thư viện client nào cũng đọc được lời giải thích."""
    return JSONResponse({"error": {"message": message, "type": ERROR_TYPES.get(status, "server_error"), "code": status}}, status_code=status)


class BadRequest(ValueError):
    """Request sai ở phía client; lời của lỗi trả nguyên cho client với mã 400."""


@router.get("/models")
def list_models():
    return {"object": "list", "data": [{"id": name, "object": "model", "created": 0, "owned_by": "trat", "description": text}
                                       for name, text in MODELS.items()]}


def read_request(body: dict) -> tuple[dict | None, list[Image.Image]]:
    """JSON giữa thẻ <du_lieu> và các ảnh của tin nhắn user cuối cùng. Không có thẻ <du_lieu> thì data là None: client
    gọi như gọi một model OCR thường (chỉ prompt và ảnh), không theo khuôn tác vụ. JSON hỏng hay ảnh hỏng thì BadRequest: trả kết quả
    rỗng kèm mã 200 như trước 25/12/2026 thì client tưởng văn bản không có gì để trích."""
    user = next((m for m in reversed(body.get("messages", [])) if m.get("role") == "user"), {})
    content = user.get("content") or ""
    parts = [{"type": "text", "text": content}] if isinstance(content, str) else content
    text, images = "", []
    for part in parts:
        if part.get("type") == "text":
            text += part.get("text", "")
        elif part.get("type") == "image_url":
            url = (part.get("image_url") or {}).get("url", "")
            if not url.startswith("data:"):
                raise BadRequest(f"ảnh thứ {len(images) + 1} không phải dạng data:image/...;base64; Trát không tải ảnh từ địa chỉ web")
            try:
                images.append(Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).convert("RGB"))
            except Exception as problem:
                raise BadRequest(f"không mở được ảnh thứ {len(images) + 1}; Trát nhận ảnh PNG, JPEG mã hoá base64") from problem
    match = DATA.search(text)
    if not match:
        return None, images
    try:
        data = json.loads(match[1].strip() or "{}", strict=False)  # chỗ xuống dòng, tab để nguyên trong chuỗi vẫn nhận
    except json.JSONDecodeError as problem:
        raise BadRequest(f"JSON giữa thẻ <du_lieu> bị hỏng ở dòng {problem.lineno}, ký tự {problem.colno}: {problem.msg}. Hay gặp nhất là dấu "
                         "ngoặc kép trong văn bản chưa được escape") from problem
    if not isinstance(data, dict):
        raise BadRequest("phần giữa thẻ <du_lieu> phải là một object JSON")
    return data, images


@router.get("/models/{model}/files/{part}")
def model_file(model: str, part: str):
    """Tệp của bản model đang chạy, cho pod llama.cpp tải adapter của trat-chat lúc khởi động (deploy/k8s/trat-llm.yaml): ổ chứa model
    chỉ gắn được vào pod của Trát."""
    path = releases.path(model, part) if (model, part) in SHARED else None
    if path is None or not path.is_file():
        return error(404, "không có tệp này")
    return FileResponse(path, media_type="application/octet-stream")


def as_text(output) -> str:
    return output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)


def body_of(model: str, data: dict, images: list[Image.Image] = ()) -> dict:
    """Thân request /v1 cho một tác vụ có dữ liệu."""
    content: list[dict] = [{"type": "text", "text": "<du_lieu>" + json.dumps(data, ensure_ascii=False) + "</du_lieu>"}]
    for image in images:
        packed = io.BytesIO()
        image.save(packed, "JPEG", quality=92)
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(packed.getvalue()).decode()}})
    return {"model": model, "messages": [{"role": "user", "content": content}]}


def run_task(model: str, data: dict, images: list[Image.Image] = ()) -> dict:
    """Kết quả của một trong mười model nhận dữ liệu; model mượn của Trát khác thì gửi sang đó (server/upstream.py)."""
    if upstream.enabled(model):
        return json.loads(upstream.content(body_of(model, data, images)))
    full_threads()
    return HANDLERS[model](data, list(images))


def run_chat(model: str, body: dict) -> tuple[dict, str, dict]:
    """(tin nhắn trả lời, finish_reason, usage) của trat-form, trat-chat."""
    if model == "trat-form" and not upstream.enabled(model):
        full_threads()
        filled = quick_form(body)
        if filled is not None:
            return {"role": "assistant", "content": json.dumps(filled, ensure_ascii=False)}, "stop", {}
    if upstream.enabled(model):
        choice = upstream.ask({**body, "model": model, "stream": False})["choices"][0]
        return choice["message"], choice.get("finish_reason") or "stop", {}
    # hai tác vụ này chuyển tiếp nguyên tin nhắn sang llama.cpp, không đi qua HANDLERS
    if model == "trat-chat":
        if body.get("tools"):
            llm.remember(body["tools"], body.get("messages") or [])
        answer, usage = llm.message(body)
        answer.setdefault("role", "assistant")
        return answer, "tool_calls" if answer.get("tool_calls") else "stop", usage
    text, usage = llm.content(body)
    return {"role": "assistant", "content": text}, "stop", usage


def completion(model: str, started: float, message: dict, finish: str, usage: dict, warning: str | None = None) -> dict:
    counts = {k: usage.get(k, 0) for k in ("prompt_tokens", "completion_tokens", "total_tokens")}
    return {"id": f"chatcmpl-{uuid.uuid4().hex[:24]}", "object": "chat.completion", "created": int(started), "model": model,
            "choices": [{"index": 0, "message": message, "finish_reason": finish}], "usage": counts, **({"warning": warning} if warning else {})}


def stream_chat(body: dict, model: str, started: float, note) -> StreamingResponse | JSONResponse:
    """Câu trả lời trat-chat theo từng mẩu SSE. Lượt gọi ghi vào lịch sử khi mẩu cuối đã gửi xong, nên thời gian là cả câu trả lời."""
    if body.get("tools"):
        llm.remember(body["tools"], body.get("messages") or [])
    try:
        chunks = llm.stream(body, model)
        first = next(chunks, b"")
    except llm.LlmError as problem:
        note(502, str(problem))
        return error(502, str(problem))

    def relay():
        said, status, why = "", 200, None
        try:
            for chunk in itertools.chain([first], chunks):
                said += llm._text(chunk)
                yield chunk
        except llm.LlmError as problem:
            status, why = 502, str(problem)
        finally:
            note(status, why, said)
    return StreamingResponse(relay(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat/completions")
def chat_completions(body: dict, request: Request):
    model = body.get("model", "")
    started = time.time()
    key_id, ip = getattr(request.state, "api_key", "env"), access.client_ip(request)

    def note(status: int, why: str | None = None, response=None) -> None:
        calls.record(key_id, model if model in MODELS else "", started, status, ip, why, body, response)

    if model not in MODELS:
        why = f"không có model {model}; các model của Trát: {', '.join(MODELS)}"
        note(400, f"không có model {str(model)[:60]}")
        return error(400, why)
    refused = access.check(key_id, model, ip)
    if refused:
        note(*refused)
        return error(*refused)
    if model == "trat-chat" and body.get("stream") and not upstream.enabled(model):
        return stream_chat(body, model, started, note)
    warning = None
    try:
        if model in ("trat-form", "trat-chat"):
            message, finish, usage = run_chat(model, body)
        else:
            data, images = read_request(body)
            output = run_task(model, data or {}, images)
            if data is None and model == "trat-ocr":
                # client OCR thường chờ chữ thuần trong content; các trang cách nhau một dòng trống
                output = "\n\n".join(page["text"] for page in output["pages"] if page["text"].strip())
            elif data is None:
                # vẫn trả 200: phép thử kết nối của client chỉ gửi một câu chào, không kèm dữ liệu
                warning = "không thấy thẻ <du_lieu> trong tin nhắn user, nên Trát không có dữ liệu để chạy"
            message, finish, usage = {"role": "assistant", "content": as_text(output)}, "stop", {}
    except BadRequest as problem:
        note(400, str(problem))
        return error(400, str(problem))
    except (llm.LlmError, upstream.UpstreamError) as problem:
        note(502, str(problem))
        return error(502, str(problem))
    except Exception as problem:
        traceback.print_exc()
        note(500, f"{type(problem).__name__}: {problem}"[:300])
        return error(500, f"Trát gặp lỗi khi chạy {model}, xem lượt gọi này ở trang Model để biết chi tiết")
    note(200, warning, message.get("content") or message.get("tool_calls"))
    return completion(model, started, message, finish, usage, warning)


def suggested(value, confidence: float, reason: str) -> dict | None:
    if value in (None, ""):
        return None
    return {"value": value, "confidence": round(max(0.0, min(confidence, 1.0)), 3), "reason": reason[:160]}


# ---- trat-ocr

def ocr_weights() -> str | None:
    """Weights VietOCR của bản trat-ocr đang chạy; chưa phát hành thì lấy model mặc định cũ trong cài đặt."""
    released = releases.path("trat-ocr", "recognizer")
    if released and released.exists():
        return str(released)
    return models.weights_path(store.get_setting("default_model", "base"))


def lite_weights() -> Path | None:
    """Model đọc lượt đầu đi kèm bản trat-ocr đang chạy (trat/litereader.py); None thì VietOCR đọc mọi dòng."""
    return releases.path("trat-ocr", "lite")


def ocr_page(image: Image.Image) -> tuple[list[dict], str]:
    """Các dòng (chữ, độ tin cậy, khung theo pixel) và chữ cả trang; trang vừa đọc rồi thì lấy lại kết quả (server/pagecache.py)."""
    key = (ocr_weights(), str(lite_weights()), image.mode, image.size, hashlib.blake2b(image.tobytes(), digest_size=20).digest())
    return pages_read.get(key, lambda: read_page(image))


def read_page(image: Image.Image) -> tuple[list[dict], str]:
    """engine.lock giới hạn số trang đọc cùng lúc."""
    with engine.lock:
        # prepare: nắn trang chụp nghiêng, chụm phối cảnh về phẳng trước khi tìm dòng (trat.preprocess, issue #61)
        lines = engine.read_lines(image, ocr_weights(), prepare=True)
    # xếp đoạn theo khung trên trang đã nắn (page_box); khung theo ảnh gốc chỉ để trả về cho client
    text = to_lines([Piece(line["text"], tuple(line.get("page_box", line["box"])), tilted=line.get("tilted", False))
                     for line in lines if line["text"].strip()])
    return lines, text


def ocr(data: dict, images: list[Image.Image]) -> dict:
    pages = []
    for number, image in enumerate(images, 1):
        _, text = ocr_page(image)
        pages.append({"no": number, "text": text, "quality": "GOOD" if text.strip() else "BLANK"})
    return {"pages": pages}


# ---- trat-form

def form_dir() -> Path | None:
    return releases.path("trat-form", "form")


def quick_form(body: dict) -> dict | None:
    """Tờ khai hoạt động báo chí thì model gắn nhãn (trat.formmodel) điền trong vài giây; trang hộ chiếu đính kèm hồ sơ, gửi lên với
    cùng khuôn ấy, thì đọc bằng luật (trat.passport); giấy tờ khác về người thì Gemma đọc riêng phần người (trat.papers). None khi khuôn
    client gửi là loại biểu mẫu khác, chưa phát hành model gắn nhãn, hay nó nhận ra quá ít trường; lúc đó Gemma điền như với mọi biểu mẫu."""
    schema = ((body.get("response_format") or {}).get("json_schema") or {}).get("schema")
    if not supports(schema):
        return None
    text = source(body.get("messages") or [])
    people = passport.members(text)
    if people:
        return people_only(people, schema)
    # model gắn nhãn học tờ khai: gặp giấy tờ khác nó vẫn nhặt ra vài trường lẻ, nên không có chữ nào hay gặp trên tờ khai, công hàm thì không
    # dùng nó. Giấy ấy có thông tin về người thì hỏi Gemma riêng phần người (trat.papers); vé máy bay, danh mục thiết bị thì trả trống ngay
    personal = papers.is_personal(text)
    if personal or not passport.PRESS_FORM.search(fold(text)):
        if not personal and not passport.ABOUT_PERSON.search(fold(text)):
            return people_only([], schema)
        try:
            people = papers.members(llm.content(papers.request(text))[0], text)
        except llm.LlmError:
            return None  # đường chung bên dưới gọi lại và báo lỗi cho client
        return None if people is None else people_only(people, schema)
    if not form_model.available(form_dir()):
        return None
    spans = form_model.tag(form_dir(), text)
    if len({s["label"] for s in spans}) < 4:
        return None
    return fill(spans, schema)


# ---- trat-extract, trat-classify

def catalog(data: dict, key: str) -> list[str]:
    """Danh mục hệ thống cho phép; phần tử có thể là chuỗi hay object có tên."""
    items = (data.get("catalogs") or {}).get(key) or []
    return [i if isinstance(i, str) else str(i.get("name") or i.get("label") or i.get("value") or "") for i in items]


def pick(value: str, choices: list[str]) -> str | None:
    """Giá trị trong danh mục khớp value khi bỏ dấu và viết thường; danh mục trống thì giữ value."""
    if not choices:
        return value
    return next((c for c in choices if fold(c).strip() == fold(value).strip()), None)


MARKS = {"urgency": ["HỎA TỐC", "THƯỢNG KHẨN", "KHẨN"], "secrecy": ["TUYỆT MẬT", "TỐI MẬT", "MẬT"]}


def _letters(text: str) -> list[str]:
    return [c for c in text if c.isalpha()]


def mark(text: str, kind: str, choices: list[str]) -> dict | None:
    """Dấu mức khẩn, mức mật in hoa ở phần đầu văn bản; không có dấu thì "Thường" với độ tin cậy 0,6."""
    head = "\n".join(text.splitlines()[:20])
    # dấu đóng tay (HỎA TỐC trong mũi tên đóng chéo) OCR hay đọc sai dấu thanh, dính thêm ký tự lề: "THÒA TỐC", ") HÓA TỐC"
    # (issue #14). Dòng ngắn đứng riêng mà chữ cái bỏ dấu đúng tên mức khẩn thì nhận; chỉ xét dòng ngắn để không bắt nhầm
    # cụm trong câu như "tối ưu hóa tốc độ".
    stamps = {re.sub(r"[^a-z]", "", fold(line)) for line in head.splitlines() if len(_letters(line)) <= 15}
    for word in MARKS[kind]:
        loose = kind == "urgency" and word != "KHẨN" and any(re.sub(r"[^a-z]", "", fold(word)) in s for s in stamps)
        if loose or re.search(rf"(?<![\wÀ-ỹ]){word}(?![\wÀ-ỹ])", head):
            value = pick(word.capitalize(), choices) or pick(word.title(), choices) or (None if choices else word.capitalize())
            if value:
                return suggested(value, 0.85, f"Phần đầu văn bản có dấu {word}")
    normal = pick("Thường", choices)
    return suggested(normal, 0.6, "Không thấy dấu mức khẩn, mức mật") if normal else None


def split_text(text: str) -> tuple[str, str]:
    """Hệ thống gửi chữ văn bản liền một chuỗi; đoạn quanh khối ký đưa riêng để model thấy được người ký, vì văn bản có
    phụ lục ký ở trang giữa chứ không ở cuối (docmodel.signing_part)."""
    return (text, "") if len(text) < 2500 else (text, signing_part(text))


VV = re.compile(r"^\s*v\s*/\s*v\b", re.M)
# số ký hiệu có năm giữa hai dấu "/" ("Số: 12/2026/QĐ-UBND", văn bản ký số để trống con số) là văn bản quy phạm pháp luật
NORMATIVE = re.compile(r"^\s*so\s*:?\s*[\d.…_ ]*/\s*\d{4}\s*/", re.M)


# dấu hiệu thể thức ở phần đầu văn bản hành chính (Nghị định 30/2020/NĐ-CP): dòng số, quốc hiệu, tiêu ngữ
FORMAT = re.compile(r"^\s*so\s*[:.]|cong\s*hoa\s*xa\s*hoi\s*chu\s*nghia|doc\s*lap\s*-?\s*tu\s*do", re.M)


def has_format(text: str, choices: list[str]) -> bool:
    """Phần đầu chữ có dấu hiệu của một văn bản: dòng số, quốc hiệu, tiêu ngữ hay dòng chỉ ghi tên một loại trong danh
    mục (issue #25). Bản scan ký số chỉ có lớp text là vài dòng thông tin chữ ký ("Người ký: ...", email, thời gian ký);
    hệ thống gửi mấy dòng đó sang thì model vẫn đoán ra loại, số, ngày dù chữ không nói gì về văn bản."""
    head = "\n".join(text.splitlines()[:25])
    return bool(FORMAT.search(fold(head))) or type_line(head, choices) is not None


def type_base(choice: str) -> str:
    """Tên loại trong danh mục bỏ phần trong ngoặc: "Quyết định (cá biệt)" thành "Quyết định"."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", choice).strip()


def pick_type(name: str, choices: list[str], normative: bool = False) -> str | None:
    """Mục trong danh mục loại văn bản ứng với tên loại trơn (issue #23). Danh mục có thể tách một loại thành "(cá biệt)"
    và "(quy phạm)"; khớp nhiều mục thì chọn mục quy phạm khi normative, không thì mục còn lại."""
    if not choices:
        return name
    found = [c for c in choices if fold(type_base(c)) == fold(name).strip()]
    if len(found) < 2:
        return found[0] if found else None
    legal = [c for c in found if "quy pham" in fold(c)]
    other = [c for c in found if c not in legal]
    return ((legal or other) if normative else (other or legal))[0]


def is_normative(text: str) -> bool:
    return bool(NORMATIVE.search(fold("\n".join(text.splitlines()[:25]))))


def type_dir(model: str) -> Path:
    """Model phân loại của bản đang chạy; trat-classify chưa phát hành riêng thì dùng chung với trat-extract."""
    return releases.path(model, "type") or releases.path("trat-extract", "type") or TYPE_DIR


def abstract_dir() -> Path:
    return releases.path("trat-classify", "abstract") or ABSTRACT_DIR


def fields_dir() -> Path:
    return releases.path("trat-extract", "fields") or FIELDS_DIR


def field_dir() -> Path:
    return releases.path("trat-classify", "field") or FIELD_DIR


def type_line(text: str, choices: list[str]) -> str | None:
    """Loại trong danh mục mà phần đầu văn bản có một dòng chỉ ghi tên loại đó ("BÁO CÁO", "TỜ TRÌNH"). Model loại chỉ
    biết các loại có trên cổng Chính phủ, nên không bao giờ trả Báo cáo, Tờ trình, Kế hoạch dù dòng tên loại ghi rõ."""
    def key(value: str) -> str:
        return " ".join(re.sub(r"[^a-z0-9 ]", " ", fold(value)).split())

    lines = {key(part) for line in text.splitlines()[:25] for part in line.split("|")}
    found = [type_base(c) for c in choices if c.strip() and key(type_base(c)) in lines]
    return pick_type(max(found, key=len), choices, is_normative(text)) if found else None


def doc_type(model: str, first: str, last: str, choices: list[str], reason: str) -> dict | None:
    # văn bản hợp nhất giữ dòng tên loại của văn bản gốc ("THÔNG TƯ"), chỉ số ký hiệu và khối xác thực cho biết nó là
    # văn bản hợp nhất; model đọc cả văn bản nhận ra loại này nên để model quyết
    consolidated = re.search(r"hop\s*nhat|vbhn", fold(first + "\n" + last))
    title = None if consolidated else type_line(first, choices)
    if title:
        return suggested(title, 0.9, "Phần đầu văn bản có dòng tên loại văn bản")
    # hướng dẫn của hệ thống: có dòng "V/v ..." mà không ghi tên loại thì là Công văn
    if VV.search(fold("\n".join(first.splitlines()[:25]))):
        value = pick_type("Công văn", choices)
        if value:
            return suggested(value, 0.9, "Có dòng V/v, không ghi tên loại văn bản")
    name, confidence = docs.doc_type(type_dir(model), first, last)
    value = pick_type(name, choices, is_normative(first)) if name != "Khác" else None
    return suggested(value, confidence, reason)


def extract(data: dict, images: list[Image.Image]) -> dict:
    text = data.get("text") or ""
    empty = {k: None for k in ("issuingOrgName", "parentOrgName", "symbolNumber", "documentDate", "docType", "abstractText",
                               "signerName", "signerTitle", "urgency", "secrecy")}
    if not text.strip() or not docs.available(type_dir("trat-extract"), fields_dir()):
        return empty
    if not has_format(text, catalog(data, "docTypes")):
        return empty
    first, last = split_text(text)
    raw_first, first = first, strip_stamp(first)  # dấu "ĐẾN" OCR đọc lẫn vào trích yếu thì model bỏ trống trích yếu
    found = {f: v for f, v in docs.fields(fields_dir(), first, last).items() if v[1] >= MIN_CONFIDENCE}
    if "signer" not in found and raw_first != first:
        # bỏ dấu làm đổi chữ model đọc, có khi tên người ký đang sát ngưỡng thì rơi xuống dưới; đọc lại trên chữ gốc
        again = docs.fields(fields_dir(), raw_first, last).get("signer")
        if again and again[1] >= MIN_CONFIDENCE:
            found["signer"] = again
    out = dict(empty)
    if "number" in found:
        value, confidence = found["number"]
        number = re.sub(r"^\s*số\s*:?\s*", "", value, flags=re.I).replace(" ", "")
        number = re.sub(r"-{2,}", "-", number)  # OCR đọc vệt mực cạnh gạch nối thành "834/QĐ--TTg"
        # văn bản ký số để trống con số trong lớp text ("/2025/QĐ-UBND"); trả nửa ký hiệu thì người dùng dễ nhận nhầm
        if re.match(r"\d", number):
            out["symbolNumber"] = suggested(number, confidence, "Dòng số ký hiệu ở phần đầu văn bản")
    if "date" in found:
        value, confidence = found["date"]
        day = to_date(value)
        if day:
            d, m, y = day.split("-")
            out["documentDate"] = suggested(f"{y}-{m}-{d}", confidence, f"Dòng ngày: {value}")
    if "summary" in found:
        value, confidence = found["summary"]
        out["abstractText"] = suggested(fix_abstract(first, " ".join(value.split())), confidence,
                                        "Dòng trích yếu dưới tên loại văn bản")
    have = (out["abstractText"] or {}).get("value") or ""
    whole = complete_abstract(have, abstract_by_rule(raw_first))
    if whole != have:
        out["abstractText"] = suggested(whole, 0.6, "Các dòng dưới tên loại hay sau chữ V/v")
    if "signer" in found:
        value, confidence = found["signer"]
        value = whole_name(last or first, value)
        out["signerName"] = suggested(value, confidence, "Họ tên ở khối chữ ký")
        # chức vụ đọc bằng luật quanh dòng tên nên không chắc hơn chính tên đó
        # văn bản ngắn có khối ký ngay trang đầu, khi ấy last là đoạn cuối văn bản, không có tên người ký
        title = signer_title(last or first, value) or signer_title(first, value)
        if title:
            out["signerTitle"] = suggested(title, min(confidence, 0.8), "Dòng chức vụ ngay trên họ tên người ký")
    issuing, parent = org_names(first)
    if issuing:
        issuing = re.sub(r"^[\d\W_]+", "", issuing) or None  # OCR đọc lẫn số trang, dấu câu trước tên ("12, THỦ TƯỚNG")
    if issuing:
        out["issuingOrgName"] = suggested(issuing, 0.8, "Tên cơ quan ở góc trên bên trái, dòng cuối trước số ký hiệu")
    elif out["symbolNumber"]:
        from_symbol = org_from_symbol(out["symbolNumber"]["value"])
        out["issuingOrgName"] = suggested(from_symbol, 0.6, "Suy từ phần viết tắt của số ký hiệu")
    if parent:
        out["parentOrgName"] = suggested(parent, 0.7, "Tên cơ quan ở góc trên bên trái, dòng trên tên cơ quan ban hành")
    out["docType"] = doc_type("trat-extract", first, last, catalog(data, "docTypes"), "Phân loại theo nội dung và thể thức")
    out["urgency"] = mark(text, "urgency", catalog(data, "urgency"))
    out["secrecy"] = mark(text, "secrecy", catalog(data, "secrecy"))
    return out


def type_prefix(abstract: str, choices: list[str]) -> str | None:
    """Loại trong danh mục mà trích yếu mở đầu bằng tên của nó ("Báo cáo tình hình ..."); nhiều loại khớp thì lấy tên dài
    nhất ("Thông tư liên tịch" trước "Thông tư")."""
    head = fold(" ".join(abstract.split()))
    found = [type_base(c) for c in choices if c.strip() and re.match(re.escape(fold(type_base(c))) + r"(?![a-z0-9])", head)]
    # trích yếu lúc soạn chưa có số ký hiệu: chọn văn bản cá biệt
    return pick_type(max(found, key=len), choices) if found else None


def abstract_type(abstract: str, choices: list[str]) -> dict | None:
    """Loại văn bản khi chỉ có trích yếu, lúc soạn văn bản đi chưa có dự thảo (issue #11). Model loại đọc cả văn bản thì
    đoán gần như bừa trên một dòng trích yếu, nên dùng model train riêng trên trích yếu; độ tin cậy dưới ngưỡng chọn trên
    tập val (min_confidence trong report.json) thì không gợi ý."""
    # chỉ chữ viết tắt "V/v": trích yếu viết đủ "Về việc ..." trên cổng Chính phủ phần lớn là quyết định (issue #23)
    if VV.search(fold(abstract)):
        value = pick_type("Công văn", choices)
        return suggested(value, 0.9, "Trích yếu mở đầu bằng V/v") if value else None
    folder = abstract_dir()
    if not docs.available(folder):
        return None
    name, confidence = docs.doc_type(folder, abstract, "", kind="abstract")
    threshold = json.loads((folder / "report.json").read_text(encoding="utf-8")).get("min_confidence", 0.0)
    value = pick_type(name, choices) if name != "Khác" and confidence >= threshold else None
    return suggested(value, confidence, "Phân loại theo trích yếu") if value else None


def field_confidence(cosine: float, table: list) -> float:
    """Tỷ lệ gợi ý đúng đo trên calib ở mốc cosine cao nhất không vượt cosine này (confidence trong report.json)."""
    rate = next((r for mark, r in reversed(table) if cosine >= mark), None)
    return rate if rate is not None else cosine


def suggest_field(abstract: str, draft: str, choices: list[str]) -> dict | None:
    """Lĩnh vực trong danh sách cơ quan gửi kèm (issue #17). Danh sách mỗi cơ quan một khác nên không có bộ phân loại cố
    định: trích yếu (chưa có thì 25 dòng đầu dự thảo) chứa nguyên một tên trong danh sách thì lấy tên đó; không thì model
    e5-small chọn tên có cosine cao nhất, dưới min_cosine trong report.json thì null, vì gợi ý sai tốn công người sửa hơn
    là để trống."""
    choices = list(dict.fromkeys(c for c in choices if c.strip()))
    if not choices:
        return None
    text = abstract.strip() or "\n".join(draft.splitlines()[:25])
    if not text.strip():
        return None
    hits = set(name_hits(text, choices))
    # tên nằm trong một tên khác cũng khớp ("Tài chính" trong "Tài chính - Ngân hàng") thì giữ tên dài
    hits = {h for h in hits if not any(h != o and words(h) in words(o) for o in hits)}
    where = "trích yếu" if abstract.strip() else "phần đầu dự thảo"
    if len(hits) == 1:
        name = hits.pop()
        return suggested(name, 0.9, f"{where.capitalize()} có tên lĩnh vực “{name}”")
    folder = field_dir()
    if not field_model.available(folder):
        return None
    scores = field_model.scores(folder, [text], choices)[0]
    settings = field_model.settings(folder)
    best = max(range(len(choices)), key=scores.__getitem__)
    cosine = scores[best]
    if cosine < settings.get("min_cosine", 0.0):
        return None
    reason = f"Tên trong danh sách gần nghĩa nhất với {where} (cosine {cosine:.2f})".replace(".", ",")
    return suggested(choices[best], field_confidence(cosine, settings.get("confidence") or []), reason)


def classify(data: dict, images: list[Image.Image]) -> dict:
    abstract, draft = data.get("abstract") or "", data.get("text") or ""
    text = "\n".join(t for t in (abstract, draft) if t)
    out = {"docType": None, "field": None, "urgency": None, "secrecy": None, "abstractText": None}
    if not text.strip():
        return out
    choices = catalog(data, "docTypes")
    prefix = type_prefix(abstract, choices)
    if prefix:
        out["docType"] = suggested(prefix, 0.9, "Trích yếu mở đầu bằng tên loại văn bản")
    elif not draft.strip():
        out["docType"] = abstract_type(abstract, choices)
    elif docs.available(type_dir("trat-classify")):
        first, last = split_text(text)
        out["docType"] = doc_type("trat-classify", first, last, choices, "Phân loại theo trích yếu và dự thảo")
    out["field"] = suggest_field(abstract, draft, catalog(data, "fields"))
    out["urgency"] = mark(text, "urgency", catalog(data, "urgency"))
    out["secrecy"] = mark(text, "secrecy", catalog(data, "secrecy"))
    return out


# ---- trat-sign-layout

NUMBER = re.compile(r"^\s*so\s*[:.]?\s*(\S*/|\.{2,}|#|$)")
DATE = re.compile(r"ngay\s*[\d.…_ ]*\s*thang\s*[\d.…_ ]*\s*nam")
TITLE_PREFIX = re.compile(r"^\s*(tm|kt|tl|tuq|q|ttl)\s*\.")


def zones_path() -> Path | None:
    """Model tìm vùng ký (trat.signnet) của bản đang chạy; chưa phát hành thì model/signzone/zones.pt nếu có."""
    return releases.path("trat-sign-layout", "zones") or ZONES_PATH / "zones.pt"


def initial_path() -> Path | None:
    """Bộ chấm dòng ký nháy (scripts.train_initial --no-meta); chưa phát hành thì model/signzone/initial.pkl nếu có."""
    return releases.path("trat-sign-layout", "initial") or ZONES_PATH / "initial.pkl"


def signer_names(data: dict) -> list[str]:
    """Họ tên người ký; hệ thống gửi kèm chức vụ sau dấu gạch hay dấu phẩy ("Nguyễn Văn Tổng - Tổng Giám đốc") nên cắt
    phần đó đi, không thì tên không bao giờ khớp dòng họ tên trên trang."""
    out = []
    for s in data.get("signers") or []:
        name = s if isinstance(s, str) else str(s.get("name") or s.get("fullName") or s.get("userName") or "")
        out.append(re.split(r"\s+[-\u2013\u2014]\s+|,", name)[0].strip())
    return out


def narrow_date(zones: list[dict], date: dict, page: int) -> None:
    """Ô ngày thu về chỗ còn trống trên dòng ngày in sẵn ("ngày … tháng 12 năm 2026"), dòng đã đủ thì về con số ngày. Model tìm vùng ký
    khoanh cả dòng, mà hệ thống ghi ngày vào giữa ô, nên để nguyên thì chữ ghi đè lên chữ in. Lớp chữ cho biết chỗ ấy nằm từ đâu tới đâu."""
    slots = date.get("slots") or {}
    blank = [slots[k]["box"] for k in ("DAY", "MONTH") if k in slots and not slots[k]["filled"]] or [slots[k]["box"] for k in ("DAY",) if k in slots]
    if not blank:
        return
    box = [min(b[0] for b in blank), blank[0][1], max(b[2] for b in blank), blank[0][3]]
    for z in zones:
        if z["kind"] == "DATE" and z["page"] == page and z["box"][0] <= box[2] and box[0] <= z["box"][2] and z["box"][1] <= box[3] and box[1] <= z["box"][3]:
            z["box"] = box


def sign_layout(data: dict, images: list[Image.Image]) -> dict:
    """Mốc theo Nghị định 30/2020/NĐ-CP: dòng số ở cột trái phần đầu trang 1, dòng ngày ở cột phải, "./." cuối nội
    dung, "Nơi nhận:" bên trái, khối chữ ký bên phải gồm các dòng chức vụ in hoa rồi họ tên người ký."""
    pages = data.get("pages") or []
    main = data.get("fileRole") != "APPENDIX_SEPARATE"
    out = {"numberLine": None, "dateLine": None, "signBlocks": [], "endMark": None, "recipientsLine": None,
           "appendices": [], "scanned": [], "notes": [], "confidence": None,
           "zones": [], "initialLine": None}
    lines = [(page_number(p, i), line) for i, p in enumerate(pages) for line in p.get("lines") or []]
    # vùng ký theo phần trăm trang (issue #31): hệ thống chưa đọc zones, initialLine; scanned thì đã đọc
    out["zones"], out["initialLine"] = find_zones(zone_models, zones_path(), initial_path(), pages, images,
                                                  int(data.get("pageCount") or len(pages)))
    out["fill"] = fill_info(data, pages, images, out["zones"])
    # ô chỗ trống ngày, tháng, năm (issue #54) chỉ để ghi số, ngày: hệ thống không có loại ô này nên bỏ khỏi zones, giữ
    # trong fill.zones để lần ghi sau (POST /api/fill) dùng lại
    out["fill"]["zones"] = [z for z in out["zones"] if z.get("slot")]
    out["zones"] = [z for z in out["zones"] if not z.get("slot")]
    if pages and pages[0].get("hasText", True) and pages[0].get("lines"):
        narrow_date(out["zones"], out["fill"].get("date") or {}, page_number(pages[0], 0))
    text_pages = {page_number(p, i) for i, p in enumerate(pages) if p.get("hasText", True)}
    out["scanned"] = [{"page": z["page"], "kind": z["kind"], "box": z["box"]} for z in out["zones"]
                      if z["page"] not in text_pages and z["kind"] in SCANNED_KINDS]
    if not lines:
        return out
    first_page = lines[0][0]
    for page, line in lines:
        text, box = fold(line.get("text", "")), line.get("box") or [0, 0, 0, 0]
        if page == first_page and box[1] < 35 and main:
            if out["numberLine"] is None and NUMBER.search(text):
                out["numberLine"] = line.get("id")
            if out["dateLine"] is None and DATE.search(text) and box[0] > 35:
                out["dateLine"] = line.get("id")
        if re.sub(r"\s+", "", text).endswith("./."):  # lớp text hay tách dấu kết thúc thành "./ ."
            out["endMark"] = line.get("id")
        if re.match(r"^\s*noi nhan\s*:?", text):
            out["recipientsLine"] = line.get("id")
    # khối chữ ký: cột phải, từ ngang dòng "Nơi nhận" trở xuống (không có thì sau "./.", không có nữa thì trang cuối);
    # vài dòng chức vụ in hoa liền nhau rồi tới dòng họ tên viết hoa chữ đầu mỗi tiếng
    names = signer_names(data)
    index = {l.get("id"): k for k, (_, l) in enumerate(lines)}
    if out["recipientsLine"] is not None:
        k = index[out["recipientsLine"]]
        page, top = lines[k][0], (lines[k][1].get("box") or [0, 0, 0, 0])[1] - 3
        tail = [x for x in lines[k - 8 if k >= 8 else 0:] if x[0] == page and (x[1].get("box") or [0, 0, 0, 0])[1] >= top]
    elif out["endMark"] is not None:
        tail = lines[index[out["endMark"]] + 1:]
    else:
        tail = [x for x in lines if x[0] == lines[-1][0]]
    block: dict | None = None
    for _, line in tail:
        text, box = line.get("text", "").strip(), line.get("box") or [0, 0, 0, 0]
        folded = fold(text)
        letters = [c for c in text if c.isalpha()]
        if box[0] < 40 or len(letters) < 2 or folded.startswith("(") or ("ky" in folded and "ghi ro" in folded):
            continue
        is_title = (text == text.upper() and len(letters) >= 3) or TITLE_PREFIX.match(folded)
        words = text.replace(".", " ").split()
        is_name = 2 <= len(words) <= 6 and all(w[0].isupper() for w in words if w[0].isalpha()) and not any(c.isdigit() for c in text)
        if is_title and (block is None or block["nameLine"] is None):
            block = block or {"titleLines": [], "nameLine": None, "signerIndex": None, "role": "MAIN"}
            block["titleLines"].append(line.get("id"))
        elif block and block["nameLine"] is None and is_name:
            block["nameLine"] = line.get("id")
            block["signerIndex"] = next((k for k, n in enumerate(names) if n and fold(n) in folded), None)
            out["signBlocks"].append(block)
            block = None
    for k, b in enumerate(out["signBlocks"]):
        b["role"] = "MAIN" if k == 0 else "OTHER"
    found = sum(x is not None for x in (out["numberLine"], out["dateLine"])) + bool(out["signBlocks"])
    out["confidence"] = round(0.4 + 0.15 * found, 2)
    return out


# ---- ghi số, ngày (issue #52)

FILL_KEYS = ("issueNumber", "issueDate", "day", "month", "year", "docType", "symbol", "place", "boxes", "edit")


def scan_rows(image: Image.Image, zones: list[dict], first: int = 1) -> tuple[list, list[dict]]:
    """Bản scan không có lớp text: OCR dải ngang quanh ô số, ô ngày để có hàng chữ chứa ô, kèm đường chân chữ và khung
    từng từ đọc từ vết mực (trat.fill.ocr_rows). Ô số có số viết tay thì nới khung model theo vết mực (widen_left). Trả
    các hàng và danh sách ô đã nới. Chỉ đọc vài dòng nên nhanh hơn OCR cả trang nhiều."""
    width, height = image.size
    rows, seen = [], set()
    picked = filling.pick_slots(zones, first)
    # dòng model không tìm ra thì cả dòng sẽ đặt ở chỗ mặc định: đọc cả dải quanh chỗ đó để biết có đè lên chữ không
    spots = filling.defaults()["line"]
    bands = [z["box"] if z else [0, spots[k][1] - 5, 100, spots[k][3] + 5] for k, z in picked.items()]
    with engine.lock:
        for x0, y0, x1, y1 in bands:
            top = max(0, round((y0 - 1.5) * height / 100))
            band = image.crop((0, top, width, min(height, round((y1 + 1.5) * height / 100))))
            for line in engine.read_lines(band, ocr_weights()):
                box = [line["box"][0], line["box"][1] + top, line["box"][2], line["box"][3] + top]
                key = (line["text"], round(box[1] / 4))
                if line["text"].strip() and key not in seen:
                    seen.add(key)
                    rows += filling.ocr_rows([{"text": line["text"], "box": box}], width, height, image)
    rows = filling.dedupe_rows(rows)
    number = picked.get("NUMBER")
    zones = [dict(z, box=filling.widen_left(image, z["box"])) if z is number else z for z in zones]
    return rows, zones


def fill_info(data: dict, pages: list[dict], images: list[Image.Image], zones: list[dict]) -> dict:
    """Trường fill của trat-sign-layout: các chỗ trống trên dòng số, dòng ngày của trang đầu, chữ đang có, chữ sẽ ghi,
    phông, đường chân chữ, gợi ý thể thức (trat/fill.py). Trang đầu có lớp text thì dùng các dòng hệ thống gửi; bản scan
    thì OCR quanh hai ô."""
    first = page_number(pages[0], 0) if pages else 1
    values = {key: data.get(key) for key in FILL_KEYS if data.get(key) is not None}
    rows = []
    image = None
    if pages and pages[0].get("hasText", True) and pages[0].get("lines"):
        rows = filling.line_rows(pages[0]["lines"])
    elif images:
        image = images[0]
        rows, zones = scan_rows(image, zones, first)
    found = filling.analyze(zones, rows, first, values, image)
    found.pop("rows", None)
    return found


# ---- trat-related

def related_dir() -> Path:
    return releases.path("trat-related", "model") or RELATED_DIR


def related(data: dict, images: list[Image.Image]) -> dict:
    """Chọn trong data["candidates"] những văn bản liên quan tới data["doc"] (issue #62). Model chưa có, văn bản đang xem
    không có trích yếu hay không có ứng viên thì trả danh sách rỗng, vì gợi ý sai tốn công người sửa hơn là để trống."""
    doc = data.get("doc") or {}
    candidates = [c for c in data.get("candidates") or [] if c.get("id") is not None and (c.get("abstract") or "").strip()]
    folder = related_dir()
    if not candidates or not (doc.get("abstract") or "").strip() or not related_model.available(folder):
        return {"items": []}
    scores = related_model.scores(folder, doc_text(doc.get("abstract"), doc.get("issuingOrg")),
                                  [doc_text(c.get("abstract"), c.get("org")) for c in candidates])
    threshold = related_model.settings(folder).get("min_score", 0.5)
    return {"items": choose(doc, candidates, scores, threshold)}


# ---- trat-route

def route_dir() -> Path:
    return releases.path("trat-route", "model") or ROUTE_DIR


def route(data: dict, images: list[Image.Image]) -> dict:
    """Gợi ý nơi chủ trì, phối hợp cho văn bản đến (issue #64), chấm bằng bi-encoder (trat/routemodel.py). Model chưa
    có hay không có ứng viên thì trả danh sách rỗng."""
    doc = data.get("doc") or {}
    candidates = [c for c in data.get("candidates") or [] if c.get("id") is not None and (c.get("name") or "").strip()]
    folder = route_dir()
    query = route_doc_text(doc)
    if not candidates or not query or not route_model.available(folder):
        return {"items": []}
    pool = len(candidates)
    if pool > ROUTE_MAX_SCORED:
        words = set(fold_words(query))
        candidates = sorted(candidates, key=lambda c: -len(words & set(fold_words(candidate_text(c)))))[:ROUTE_MAX_SCORED]
    scores = route_model.scores(folder, query, [candidate_text(c) for c in candidates])
    return {"items": choose_route(candidates, scores, data.get("history"), pool)}


# ---- trat-search

def search(data: dict, images: list[Image.Image]) -> dict:
    """Bộ lọc tra cứu cho câu hỏi data["q"] (issue #63). today là ngày hệ thống gửi, thiếu hay sai dạng thì lấy ngày ở
    máy chủ; criteria là các tiêu chí được phép, bộ lọc ngoài danh sách ấy không trả."""
    q = (data.get("q") or "").strip()
    if not q:
        return {"kind": None, "filters": [], "keywords": None, "fullText": False}
    try:
        today = date.fromisoformat(str(data.get("today"))[:10])
    except ValueError:
        today = date.today()
    return parse_search(q, today, data.get("criteria") or [])


# ---- trat-summary, trat-draft, trat-retention

def summary(data: dict, images: list[Image.Image]) -> dict:
    """Tóm tắt văn bản (trat/summary.py). Câu mở và các việc dựng bằng luật; Gemma chỉ viết phần nội dung chính và ý
    chính. llama.cpp không trả lời được thì vẫn trả câu mở và các việc, vì phần đó không cần model."""
    body = summarizing.request(data)
    written = None
    if body:
        try:
            text, _ = llm.content(body)
            written = json.loads(text)
        except (llm.LlmError, ValueError):
            written = None
    return summarizing.finish(data, written)


def draft(data: dict, images: list[Image.Image]) -> dict:
    """Gợi ý dàn ý và phần thân văn bản đi (trat/draft.py). Lỗi llama.cpp thành lỗi 502, vì không có gì để gợi ý."""
    body = drafting.request(data)
    if body is None:
        return {"outline": [], "body": ""}
    text = llm.content(body)[0] if body else ""
    return drafting.finish(data, text)


def retention(data: dict, images: list[Image.Image]) -> dict:
    """Chọn mục thời hạn lưu trữ (trat/retention.py), chấm bằng model của trat-related; model chưa có thì chỉ dùng
    điểm trùng từ."""
    doc = data.get("doc") or {}
    periods = [p for p in data.get("periods") or [] if p.get("id") is not None and (p.get("name") or "").strip()]
    if not periods:
        return {"id": None, "reason": "Hệ thống không gửi mục thời hạn nào", "confidence": 0.0}
    folder = related_dir()
    scores = None
    if (doc.get("abstract") or "").strip() and related_model.available(folder):
        special = [i for i, p in enumerate(periods) if not retaining.is_general(p)]
        if len(special) > retaining.MAX_SCORED:  # bảng dài: chỉ chấm các mục có nhiều chữ chung nhất, cho kịp 20 giây
            lex = retaining.lexical(retaining.query(doc), periods)
            special = sorted(special, key=lambda i: -lex[i])[:retaining.MAX_SCORED]
        got = related_model.scores(folder, retaining.query(doc), [retaining.period_text(periods[i]) for i in special])
        scores = [0.0] * len(periods)
        for i, s in zip(special, got):
            scores[i] = s
    return retaining.choose(doc, periods, scores)


HANDLERS = {"trat-ocr": ocr, "trat-sign-layout": sign_layout, "trat-extract": extract, "trat-classify": classify,
            "trat-related": related, "trat-search": search,
            "trat-route": route, "trat-summary": summary, "trat-draft": draft, "trat-retention": retention}


# Nạp quá chừng này giây thì vẫn báo sẵn sàng: startupProbe chỉ chờ 600 giây rồi dựng lại pod, nên trên máy chậm mà cứ đợi nạp
# xong thì pod khởi động lại mãi. Đo trên cụm thì nạp mất 127-183 giây
WARM_LIMIT = 540
_started = time.monotonic()
_warmed = threading.Event()


def ready() -> bool:
    """Đã nạp và chạy thử xong các model chưa; /api/health trả lời theo hàm này."""
    return _warmed.is_set() or time.monotonic() - _started > WARM_LIMIT


def warmup() -> None:
    """Nạp sẵn model và chạy thử OCR, các model đọc chữ khi máy chủ khởi động, để lần gọi đầu của người dùng cũng nhanh như các lần
    sau; hệ thống chỉ chờ trat-extract 20 giây."""
    try:
        # OCR trước, vì nhiều người gọi nhất và lượt chạy đầu lâu nhất
        engine.warm(ocr_weights())
        # model mượn của Trát khác (server/upstream.py) thì không nạp, để dành RAM
        here = lambda model: not upstream.enabled(model)
        if here("trat-extract") and docs.available(type_dir("trat-extract"), fields_dir()):
            docs.doc_type(type_dir("trat-extract"), "Quyết định")
            docs.fields(fields_dir(), "Số: 1/QĐ-UBND")
        if here("trat-classify") and field_model.available(field_dir()):
            field_model.scores(field_dir(), ["Báo cáo"], ["Tín dụng"])
        if here("trat-related") and related_model.available(related_dir()):
            related_model.scores(related_dir(), "Báo cáo tín dụng (Ngân hàng)", ["Kế hoạch tín dụng (Ngân hàng)"])
        if here("trat-route") and route_model.available(route_dir()):
            route_model.scores(route_dir(), "Công văn của Bộ Tài chính: báo cáo tín dụng", ["Phòng Tín dụng: cho vay"])
        if here("trat-form") and form_model.available(form_dir()):
            form_model.tag(form_dir(), "Họ và tên: Nguyễn Văn A")
        zone_models.net(zones_path())
        zone_models.scorer(initial_path())
        print(f"nạp xong model sau {time.monotonic() - _started:.0f} giây", flush=True)
    except Exception as error:  # nạp sẵn hỏng thì lần gọi đầu nạp lại, không làm chết máy chủ
        print(f"không nạp sẵn được model của provider: {error!r}", flush=True)
    finally:
        _warmed.set()
