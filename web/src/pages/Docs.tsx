// Trang Docs (issue #41): cách gọi Trát và từng model trat-*, gửi gì, nhận gì, các bước bên trong, model gốc để tải về.
// Chữ viết sẵn ở đây vì khuôn request, response đi theo code của server/provider.py: sửa khuôn bên đó thì sửa cả tệp này.
// Ví dụ trả về lấy từ lần chạy thật trên công văn 686 (tools/figma/model_runs/run4.json, run5.json,
// chỉ có ở máy tôi, không có trong Git).
import { Download } from 'lucide-react'
import type { ReactNode } from 'react'
import { NavLink, useParams } from 'react-router-dom'
import type { ModelId } from '../api'
import { CodeBlock } from '../components/blocks'
import { Badge, BrandName, Card, cx } from '../components/ui'
import { useSlidePill } from '../components/useSlidePill'
import { MODELS } from '../models'
import { loaders } from '../cache'
import { useLoad } from '../useLoad'

type Base = { name: string; by: string; license: string; url: string; models: ModelId[]; note: string }

// model nền Trát train tiếp từ đó; nút tải mở trang gốc, Trát không phát tệp model đã train
const BASES: Base[] = [
  { name: 'PP-OCRv6_small_det', by: 'PaddleOCR', license: 'Apache-2.0', url: 'https://github.com/PaddlePaddle/PaddleOCR', models: ['trat-ocr'], note: 'Tìm khung dòng chữ trên ảnh trang, dùng nguyên bản.' },
  { name: 'VietOCR vgg_seq2seq', by: 'pbcquoc/vietocr', license: 'Apache-2.0', url: 'https://github.com/pbcquoc/vietocr', models: ['trat-ocr'], note: 'Đọc chữ tiếng Việt từng dòng; Trát train thêm trên dòng chữ văn bản hành chính và chữ viết tay.' },
  { name: 'BamiBERT', by: 'Qualcomm AI Research', license: 'BSD 3-Clause Clear và Qualcomm RAIL', url: 'https://huggingface.co/Qualcomm-AI-Research/BamiBERT', models: ['trat-extract', 'trat-classify'], note: 'Model ngôn ngữ tiếng Việt cỡ base; Trát train hai bản, một bản trích thông tin, một bản phân loại.' },
  { name: 'multilingual-e5-small', by: 'intfloat', license: 'MIT', url: 'https://huggingface.co/intfloat/multilingual-e5-small', models: ['trat-classify'], note: 'So nghĩa trích yếu với tên lĩnh vực; Trát train thêm trên cặp trích yếu, lĩnh vực.' },
  { name: 'bge-reranker-v2-m3', by: 'BAAI', license: 'Apache-2.0', url: 'https://huggingface.co/BAAI/bge-reranker-v2-m3', models: ['trat-related'], note: 'Cross-encoder đọc hai văn bản cùng lúc rồi chấm mức liên quan; Trát train thêm trên cặp văn bản gắn nhãn tay và cắt bảng từ vựng còn chữ Latin.' },
  { name: 'ConvNeXt-Tiny (ImageNet)', by: 'torchvision', license: 'BSD-3-Clause', url: 'https://download.pytorch.org/models/convnext_tiny-983f1562.pth', models: ['trat-sign-layout'], note: 'Phần nhìn ảnh của model tìm vùng ký; Trát gắn thêm đầu DETR rồi train trên trang văn bản đã ký.' },
  { name: 'Gemma 4 E2B (GGUF Q4_K_M)', by: 'Google DeepMind', license: 'Apache-2.0', url: 'https://huggingface.co/unsloth/gemma-4-E2B-it-GGUF', models: ['trat-form', 'trat-chat'], note: 'Language model đọc hiểu tiếng Việt, dùng nguyên bản, chạy bằng llama.cpp trên CPU.' },
]

type ModelDoc = { lead: string; send: ReactNode; request: string; receive: ReactNode; fields: [string, string][]; example: string }

const DOCS: Record<ModelId, ModelDoc> = {
  'trat-ocr': {
    lead: 'Đọc chữ trên ảnh các trang quét, trả chữ của từng trang theo thứ tự đọc.',
    send: <>Gửi ảnh từng trang (PNG hay JPEG, dạng <Mark>data:image/...;base64</Mark>), mỗi ảnh một trang. Không có thẻ <Mark>{'<du_lieu>'}</Mark> thì Trát trả chữ thuần, các trang cách nhau một dòng trống.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-ocr",
  "messages": [{
    "role": "user",
    "content": [
      {"type": "text", "text": "<du_lieu>{\\"pageFrom\\": 1, \\"language\\": \\"vi\\"}</du_lieu>"},
      {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,..."}}
    ]
  }]
}`,
    receive: <>Nội dung trả về là một JSON có danh sách <Mark>pages</Mark>, mỗi ảnh một phần tử.</>,
    fields: [['pages[].no', 'Số thứ tự trang, đếm từ 1'], ['pages[].text', 'Chữ của trang, mỗi hàng một dòng; hai cột nằm cùng một hàng nối bằng " | "'], ['pages[].quality', 'GOOD khi đọc được chữ, BLANK khi trang trắng']],
    example: `{
  "pages": [{
    "no": 1,
    "text": "UÝ BAN NHÂN DÂN | CÔNG HOÀ XÃ HÔI CHỦ NGHĨA VIÊT NAM\\nXÃ THANH THUÝ | Độc lập - Tư do - Hanh phúc\\nSố: 686/UBND-VHXH | ...",
    "quality": "GOOD"
  }]
}`,
  },
  'trat-extract': {
    lead: 'Đọc chữ của một văn bản đến rồi trả về những thông tin cần để vào sổ: số ký hiệu, ngày ban hành, trích yếu, người ký và vài trường khác.',
    send: <>Gửi chữ của văn bản (lớp text hay chữ đã OCR) trong thẻ <Mark>{'<du_lieu>'}</Mark>. Có thể gửi kèm <Mark>catalogs.docTypes</Mark> là danh mục loại văn bản của cơ quan.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-extract",
  "messages": [{
    "role": "user",
    "content": "<du_lieu>{\\"text\\": \\"Số: 686/UBND-VHXH ...\\"}</du_lieu>"
  }]
}`,
    receive: <>Nội dung trả về là một JSON. Mỗi trường gồm <Mark>value</Mark> là giá trị, <Mark>confidence</Mark> là độ tin cậy từ 0 tới 1, <Mark>reason</Mark> là lý do Trát chọn giá trị đó; không tìm thấy thì trường là null.</>,
    fields: [['symbolNumber', 'Số ký hiệu'], ['documentDate', 'Ngày ban hành, dạng năm-tháng-ngày'], ['docType', 'Loại văn bản'], ['abstractText', 'Trích yếu'], ['signerName', 'Người ký'], ['signerTitle', 'Chức vụ người ký'], ['issuingOrgName', 'Cơ quan ban hành'], ['parentOrgName', 'Cơ quan chủ quản'], ['urgency', 'Độ khẩn'], ['secrecy', 'Độ mật']],
    example: `{
  "symbolNumber": {
    "value": "686/UBND-VHXH",
    "confidence": 0.993,
    "reason": "Dòng số ký hiệu ở phần đầu văn bản"
  },
  "documentDate": {
    "value": "2025-09-25",
    "confidence": 0.991,
    "reason": "Dòng ngày: ngày 25 tháng 9 năm 2025"
  },
  "urgency": {
    "value": "Thường",
    "confidence": 0.6,
    "reason": "Không thấy dấu mức khẩn, mức mật"
  },
  ...
}`,
  },
  'trat-classify': {
    lead: 'Gợi ý loại văn bản, lĩnh vực, độ khẩn, độ mật cho văn bản đi khi người soạn vừa nhập trích yếu hay đã có dự thảo.',
    send: <>Gửi trích yếu ở <Mark>abstract</Mark>, chữ dự thảo nếu có ở <Mark>text</Mark>, cùng danh mục của cơ quan ở <Mark>catalogs</Mark>: <Mark>docTypes</Mark> là các loại văn bản, <Mark>fields</Mark> là các lĩnh vực. Danh sách lĩnh vực trống thì Trát không gợi ý lĩnh vực.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-classify",
  "messages": [{
    "role": "user",
    "content": "<du_lieu>{\\"abstract\\": \\"V/v đôn đốc thực hiện ...\\", \\"text\\": \\"\\", \\"catalogs\\": {\\"docTypes\\": [...], \\"fields\\": [...]}}</du_lieu>"
  }]
}`,
    receive: <>Mỗi trường gồm <Mark>value</Mark>, <Mark>confidence</Mark>, <Mark>reason</Mark> như trat-extract; không đủ chắc thì trường là null.</>,
    fields: [['docType', 'Loại văn bản, chọn trong docTypes nếu có gửi'], ['field', 'Lĩnh vực, chỉ chọn trong fields'], ['urgency', 'Độ khẩn'], ['secrecy', 'Độ mật'], ['abstractText', 'Luôn null: trích yếu do người soạn nhập']],
    example: `{
  "docType": {
    "value": "Công văn",
    "confidence": 0.9,
    "reason": "Có dòng V/v, không ghi tên loại văn bản"
  },
  "field": null,
  "urgency": {"value": "Thường", "confidence": 0.6, "reason": "Không thấy dấu mức khẩn, mức mật"},
  "secrecy": {"value": "Thường", "confidence": 0.6, "reason": "Không thấy dấu mức khẩn, mức mật"},
  "abstractText": null
}`,
  },
  'trat-related': {
    lead: 'Chọn trong danh sách ứng viên bạn gửi những văn bản cùng vụ việc, cùng chủ đề cụ thể với văn bản đang xem. Văn bản được nhắc số ký hiệu thì hệ thống của bạn tự tìm; ứng viên là các văn bản có trích yếu giống nhất mà chưa chắc cùng việc.',
    send: <>Gửi văn bản đang xem ở <Mark>doc</Mark> (<Mark>abstract</Mark> trích yếu, <Mark>issuingOrg</Mark> cơ quan, <Mark>text</Mark> đoạn đầu nội dung) và các ứng viên ở <Mark>candidates</Mark>, mỗi ứng viên có <Mark>id</Mark>, <Mark>symbolNumber</Mark>, <Mark>abstract</Mark>, <Mark>org</Mark>. Ứng viên không có trích yếu thì Trát bỏ qua.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-related",
  "messages": [{
    "role": "user",
    "content": "<du_lieu>{\\"doc\\": {\\"abstract\\": \\"V/v đẩy nhanh tiến độ xử lý nhà, đất dôi dư ...\\", \\"issuingOrg\\": \\"Thủ tướng Chính phủ\\", \\"text\\": \\"...\\"}, \\"candidates\\": [{\\"id\\": \\"...\\", \\"symbolNumber\\": \\"39/CĐ-TTg\\", \\"abstract\\": \\"...\\", \\"org\\": \\"Thủ tướng Chính phủ\\"}]}</du_lieu>"
  }]
}`,
    receive: <>Danh sách <Mark>items</Mark>, tối đa 5 mục, mức liên quan cao đứng trước. Không ứng viên nào đủ chắc thì danh sách rỗng.</>,
    fields: [['id', 'id của ứng viên, như bạn gửi'], ['linkType', 'REPLY, REPLACE, AMEND, BASIS khi văn bản đang xem nhắc số ký hiệu của ứng viên sau chữ trả lời, thay thế, sửa đổi, căn cứ; còn lại RELATED'], ['reason', 'Lý do ngắn, tối đa 160 ký tự'], ['confidence', 'Mức liên quan 0-1 do model chấm']],
    example: `{
  "items": [
    {
      "id": "7302b085-8da8-5f1c-9f90-f298c7644e3e",
      "linkType": "RELATED",
      "reason": "Cùng vụ việc, chủ đề theo trích yếu (độ liên quan 1,00)",
      "confidence": 1.0
    }
  ]
}`,
  },
  'trat-route': {
    lead: 'Gợi ý đơn vị hay cán bộ chủ trì, phối hợp xử lý một văn bản đến, chọn trong các ứng viên người dùng đang chọn ở bước phân phối hay giao việc.',
    send: <>Gửi văn bản đến ở <Mark>doc</Mark> (trích yếu, cơ quan gửi, loại) và các ứng viên ở <Mark>candidates</Mark>: mỗi ứng viên có <Mark>id</Mark>, <Mark>type</Mark> (UNIT hay USER), <Mark>name</Mark>, chức năng nhiệm vụ ở <Mark>duties</Mark>; cán bộ thêm <Mark>title</Mark>, <Mark>unit</Mark>. Số lần ứng viên từng chủ trì văn bản của cùng cơ quan gửi đặt ở <Mark>history</Mark>.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-route",
  "messages": [{
    "role": "user",
    "content": "<du_lieu>{\\"doc\\": {\\"abstract\\": \\"Hướng dẫn hoàn thuế giá trị gia tăng\\", \\"issuingOrg\\": \\"Bộ Tài chính\\", \\"docType\\": \\"Thông tư\\"}, \\"candidates\\": [{\\"id\\": \\"u03\\", \\"type\\": \\"UNIT\\", \\"name\\": \\"Phòng Kế hoạch - Tài chính\\", \\"duties\\": \\"Quản lý tài chính, thuế...\\"}, ...], \\"history\\": []}</du_lieu>"
  }]
}`,
    receive: <>Tối đa ba ứng viên ở <Mark>items</Mark>, điểm cao đứng trước: mục đầu là chủ trì, các mục sau là phối hợp. Chức năng nhiệm vụ khai càng rõ thì gợi ý càng đúng; ứng viên không có chức năng nhiệm vụ chỉ được chấm theo tên.</>,
    fields: [['id', 'id của ứng viên, chép từ candidates'], ['role', 'PRIMARY (chủ trì) hay COORDINATE (phối hợp)'], ['reason', 'Vì sao gợi ý, tối đa 160 ký tự'], ['confidence', 'Phần điểm của ứng viên trên tổng điểm các ứng viên, 0-1']],
    example: `{
  "items": [
    {"id": "u03", "role": "PRIMARY", "reason": "Chức năng nhiệm vụ khớp nội dung văn bản nhất trong 12 ứng viên", "confidence": 0.71},
    {"id": "u04", "role": "COORDINATE", "reason": "Chức năng nhiệm vụ khớp nội dung văn bản, xếp thứ 2 trong 12 ứng viên", "confidence": 0.12}
  ]
}`,
  },
  'trat-summary': {
    lead: 'Tóm tắt một văn bản cho lãnh đạo đọc nhanh: câu mở, nội dung chính, vài ý chính và các việc được giao kèm thời hạn.',
    send: <>Gửi thông tin văn bản: <Mark>docType</Mark>, <Mark>symbolNumber</Mark>, <Mark>documentDate</Mark> (yyyy-MM-dd), <Mark>issuingOrg</Mark>, <Mark>abstract</Mark> và chữ của văn bản ở <Mark>text</Mark>. Câu mở dựng từ các trường này, nên trường nào trống thì câu mở thiếu phần ấy.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-summary",
  "messages": [{
    "role": "user",
    "content": "<du_lieu>{\\"docType\\": \\"Công văn\\", \\"symbolNumber\\": \\"11066/VPCP-CN\\", \\"documentDate\\": \\"2026-10-30\\", \\"issuingOrg\\": \\"Văn phòng Chính phủ\\", \\"abstract\\": \\"V/v rà soát xử lý bất cập trong hoạt động thu phí điện tử đường bộ\\", \\"text\\": \\"...\\"}</du_lieu>"
  }]
}`,
    receive: <>Câu mở và các việc được tách bằng luật từ chữ của văn bản, nên thời hạn luôn là ngày có ghi trong văn bản; nội dung chính và ý chính do Gemma 4 E2B viết. Gemma không trả lời được thì vẫn có câu mở và các việc.</>,
    fields: [['summary', 'Câu mở cộng một hai câu nội dung chính, tối đa 600 ký tự'], ['keyPoints', 'Tối đa bốn ý chính'], ['actions', 'Tối đa tám việc, mỗi việc có text (cơ quan và việc, lấy nguyên chữ văn bản) và deadline (yyyy-MM-dd hay null); việc có thời hạn đứng trước']],
    example: `{
  "summary": "Công văn số 11066/VPCP-CN ngày 30/10/2026 của Văn phòng Chính phủ về rà soát xử lý bất cập trong hoạt động thu phí điện tử đường bộ. Bộ Xây dựng chủ trì phối hợp các bộ, cơ quan liên quan có giải pháp xử lý, báo cáo Thủ tướng Chính phủ trước ngày 15 tháng 11 năm 2026.",
  "keyPoints": ["Đảm bảo chủ phương tiện được quyền lựa chọn dịch vụ thanh toán phí.", "Không làm tăng mức phí theo quy định pháp luật."],
  "actions": [{"text": "Bộ Xây dựng chủ trì, phối hợp với các bộ, cơ quan ... báo cáo Thủ tướng Chính phủ trước ngày 15 tháng 11 năm 2026", "deadline": "2026-11-15"}]
}`,
  },
  'trat-draft': {
    lead: 'Gợi ý dàn ý và phần thân cho văn bản đi đang soạn, học cách viết từ văn bản tham khảo đã phát hành của cơ quan.',
    send: <>Gửi <Mark>docType</Mark>, <Mark>abstract</Mark>, ý chính người soạn gõ ở <Mark>purpose</Mark>, độ dài ở <Mark>length</Mark> (SHORT, MEDIUM, FULL), <Mark>orgName</Mark>, <Mark>recipients</Mark> và văn bản tham khảo ở <Mark>references</Mark> (symbolNumber, abstract, text). Trát chỉ đọc văn bản tham khảo đầu tiên, phần thân cắt còn 1.500 ký tự.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-draft",
  "messages": [{
    "role": "user",
    "content": "<du_lieu>{\\"docType\\": \\"Công văn\\", \\"abstract\\": \\"V/v hoàn thiện Kế hoạch hành động\\", \\"purpose\\": \\"Đề nghị Bộ Khoa học và Công nghệ hoàn thiện Kế hoạch, trình Chính phủ trước ngày 24/11/2026.\\", \\"length\\": \\"SHORT\\", \\"orgName\\": \\"Văn phòng Chính phủ\\", \\"recipients\\": [\\"Bộ Khoa học và Công nghệ\\"], \\"references\\": [{\\"symbolNumber\\": \\"...\\", \\"abstract\\": \\"...\\", \\"text\\": \\"...\\"}]}</du_lieu>"
  }]
}`,
    receive: <>Thông tin người soạn phải tự điền mà ý chính chưa có (số văn bản, ngày) nằm trong ngoặc vuông, như <Mark>[số văn bản]</Mark>. Bản FULL viết tối đa 560 token để kịp 60 giây chờ.</>,
    fields: [['outline', 'Dàn ý, 3-6 mục'], ['body', 'Phần thân, các đoạn cách nhau một dòng trống']],
    example: `{
  "outline": ["Căn cứ yêu cầu của Thủ tướng Chính phủ", "Nội dung đề nghị", "Thời hạn trình Chính phủ"],
  "body": "Căn cứ yêu cầu của Thủ tướng Chính phủ về ...\n\nĐề nghị Đảng ủy Bộ Khoa học và Công nghệ ... trình Chính phủ trước ngày 24/11/2026."
}`,
  },
  'trat-retention': {
    lead: 'Gợi ý thời hạn lưu trữ cho một văn bản: chọn một mục trong Bảng thời hạn lưu trữ mà hệ thống gửi kèm.',
    send: <>Gửi văn bản ở <Mark>doc</Mark> (<Mark>docType</Mark>, <Mark>field</Mark>, <Mark>abstract</Mark>, <Mark>issuingOrg</Mark>) và các mục ở <Mark>periods</Mark>: mỗi mục có <Mark>id</Mark>, <Mark>name</Mark>, <Mark>group</Mark>, <Mark>years</Mark>. Mục chung theo hình thức phải nằm trong nhóm có tên mở đầu bằng “Hồ sơ, tài liệu chung”.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-retention",
  "messages": [{
    "role": "user",
    "content": "<du_lieu>{\\"doc\\": {\\"docType\\": \\"Thông tư\\", \\"abstract\\": \\"Quy định về giới hạn cấp tín dụng ...\\", \\"issuingOrg\\": \\"Ngân hàng Nhà nước Việt Nam\\"}, \\"periods\\": [{\\"id\\": \\"62\\", \\"name\\": \\"Hồ sơ về giới hạn cấp tín dụng\\", \\"group\\": \\"...\\", \\"years\\": 20}, ...]}</du_lieu>"
  }]
}`,
    receive: <>Mục chuyên môn nêu đúng chủ đề được ưu tiên; không mục nào đủ gần thì Trát chọn mục chung theo hình thức văn bản (quy phạm, thông báo kết luận, công văn trao đổi, báo cáo, gửi để biết). Không có mục nào hợp thì <Mark>id</Mark> là null.</>,
    fields: [['id', 'id của mục, chép từ periods, hay null'], ['reason', 'Vì sao chọn mục này'], ['confidence', '0-1; mục chung theo hình thức luôn 0,5']],
    example: `{"id": "62", "reason": "Nội dung văn bản khớp mục “Hồ sơ về giới hạn cấp tín dụng.”", "confidence": 0.78}`,
  },
  'trat-search': {
    lead: 'Đổi câu hỏi tra cứu tự nhiên, như “công văn đến của Bộ Tài chính tháng trước”, thành bộ lọc của màn Tra cứu. Trát dùng luật nên trả lời trong vài mili giây.',
    send: <>Gửi câu hỏi ở <Mark>q</Mark>, ngày hôm nay dạng yyyy-MM-dd ở <Mark>today</Mark> (để tính “tháng trước”, “quý 3”), và các tiêu chí lọc được ở <Mark>criteria</Mark>: mỗi tiêu chí có <Mark>key</Mark>, <Mark>type</Mark>, với loại CATALOG thì kèm danh mục ở <Mark>values</Mark>. Tiêu chí không gửi thì Trát không trả bộ lọc ấy.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-search",
  "messages": [{
    "role": "user",
    "content": "<du_lieu>{\\"q\\": \\"công văn đến của Bộ Tài chính tháng trước\\", \\"today\\": \\"2026-12-20\\", \\"criteria\\": [{\\"key\\": \\"org\\", \\"type\\": \\"ORG\\"}, {\\"key\\": \\"docType\\", \\"type\\": \\"CATALOG\\", \\"values\\": [...]}, {\\"key\\": \\"date\\", \\"type\\": \\"DATE\\"}]}</du_lieu>"
  }]
}`,
    receive: <>Loại sổ văn bản ở <Mark>kind</Mark>, các bộ lọc ở <Mark>filters</Mark>, phần còn lại ở <Mark>keywords</Mark>. Tên cơ quan, người ký giữ nguyên cách người hỏi viết để hệ thống tự tra trong danh mục.</>,
    fields: [['kind', 'incoming, outgoing, internal; không rõ thì null'], ['filters', 'Danh sách {key, value}; ngày trả date_gte, date_lte dạng yyyy-MM-dd'], ['keywords', 'Từ khoá còn lại sau khi bỏ bộ lọc và từ đệm; không còn gì thì null'], ['fullText', 'true khi câu hỏi muốn tìm trong nội dung văn bản']],
    example: `{
  "kind": "incoming",
  "filters": [
    {"key": "docType", "value": "Công văn"},
    {"key": "org", "value": "Bộ Tài chính"},
    {"key": "date_gte", "value": "2026-11-01"},
    {"key": "date_lte", "value": "2026-11-30"}
  ],
  "keywords": null,
  "fullText": false
}`,
  },
  'trat-form': {
    lead: 'Đọc chữ của một biểu mẫu rồi điền các trường theo khuôn JSON bạn gửi kèm. Dùng cho biểu mẫu nói chung, vì mỗi loại một khuôn trường riêng.',
    send: <>Gửi chữ của biểu mẫu trong tin nhắn <Mark>user</Mark> như gọi một model thường, kèm lời dặn trường nào lấy ở đâu. Khuôn trường cần điền thì mô tả ở <Mark>response_format</Mark> theo JSON schema: mỗi khoá một kiểu, khoá nào cũng để trong <Mark>required</Mark> thì model mới điền đủ. Trường chỉ nhận một số giá trị, như mã quốc gia, thì liệt kê trong <Mark>enum</Mark>; model không điền được giá trị ngoài danh sách ấy.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-form",
  "messages": [{
    "role": "user",
    "content": "Đọc tờ khai dưới đây và điền các trường ...\n\n<du_lieu>\nTHE ASSOCIATED PRESS\nĐƠN ĐỀ NGHỊ HOẠT ĐỘNG BÁO CHÍ ...\n</du_lieu>"
  }],
  "temperature": 0,
  "response_format": {
    "type": "json_schema",
    "json_schema": {
      "name": "to_khai",
      "schema": {
        "type": "object",
        "properties": {
          "pressAgency": {"type": ["string", "null"]},
          "members": {"type": "array", "items": {
            "type": "object",
            "properties": {
              "fullName": {"type": ["string", "null"]},
              "dateOfBirth": {"type": ["string", "null"], "pattern": "^\\d{4}-\\d{2}-\\d{2}$"},
              "nationalityCode": {"type": ["string", "null"], "enum": ["JP", "FR", "US", null]}
            },
            "required": ["fullName", "dateOfBirth", "nationalityCode"]
          }}
        },
        "required": ["pressAgency", "members"]
      }
    }
  }
}`,
    receive: <>JSON đúng khuôn đã gửi nằm trong <Mark>content</Mark>. Trường biểu mẫu bỏ trống thì trả <Mark>null</Mark>, không đoán.</>,
    fields: [['(theo khuôn bạn gửi)', 'Trát không đặt sẵn trường nào cho tác vụ này: khoá nào trong response_format thì model điền khoá đó']],
    example: `{
  "pressAgency": "The Associated Press",
  "members": [
    {"fullName": "Michael Robert OBrien", "dateOfBirth": "1983-12-01", "nationalityCode": "US"},
    {"fullName": "Ana Beatriz Silva", "dateOfBirth": "1991-06-23", "nationalityCode": "BR"}
  ]
}`,
  },
  'trat-chat': {
    lead: 'Trả lời câu hỏi của người dùng, và gọi công cụ do bạn mô tả khi cần dữ liệu trong hệ thống của bạn.',
    send: <>Gửi cuộc trò chuyện trong <Mark>messages</Mark> và các công cụ model được gọi trong <Mark>tools</Mark>, theo chuẩn API OpenAI. Luật trả lời thì ghép vào chính lượt <Mark>user</Mark> đầu tiên chứ đừng để riêng ở lượt <Mark>system</Mark>: model gộp lượt system vào lượt user nên để riêng thì nó đọc luật xong trả lời thẳng mà không gọi công cụ nào. Thêm <Mark>stream</Mark> true thì câu trả lời về theo từng mẩu SSE.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-chat",
  "messages": [
    {"role": "user", "content": "Bạn là trợ lý tra cứu ... (luật trả lời)\n\nTìm phóng viên tên Yamada Taro"},
    {"role": "assistant", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "search_reporters", "arguments": "{\\"query\\":\\"Yamada Taro\\"}"}}]},
    {"role": "tool", "tool_call_id": "c1", "content": "{\\"total\\":1,\\"items\\":[{\\"id\\":5,\\"name\\":\\"Yamada Taro\\"}]}"}
  ],
  "tools": [{
    "type": "function",
    "function": {
      "name": "search_reporters",
      "description": "Tìm phóng viên theo tên, lọc theo loại và quốc tịch",
      "parameters": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "Họ tên hoặc một phần họ tên"}}
      }
    }
  }],
  "temperature": 0
}`,
    receive: <>Model cần dữ liệu thì <Mark>message.tool_calls</Mark> có lời gọi công cụ và <Mark>finish_reason</Mark> là <Mark>tool_calls</Mark>; bạn chạy công cụ, thêm kết quả vào <Mark>messages</Mark> rồi gọi lại. Trả lời xong thì chữ nằm trong <Mark>content</Mark>. Vòng lặp gọi công cụ nằm ở phía bạn, Trát không tự chạy công cụ nào.</>,
    fields: [['message.content', 'Câu trả lời bằng chữ, rỗng khi model đang gọi công cụ'], ['message.tool_calls[]', 'Các công cụ model muốn gọi: function.name và function.arguments (JSON dạng chuỗi)'], ['finish_reason', 'stop khi đã trả lời, tool_calls khi còn chờ kết quả công cụ']],
    example: `{
  "choices": [{
    "message": {"role": "assistant", "content": "Có 1 phóng viên tên Yamada Taro."},
    "finish_reason": "stop"
  }]
}`,
  },
  'trat-sign-layout': {
    lead: 'Gợi ý chỗ đặt chữ ký số, con dấu, ô số, ô ngày, ký nháy trên văn bản chưa ký, và chỉ ra các dòng thể thức như dòng số, dòng ngày, nơi nhận.',
    send: <>Gửi các trang ứng viên (trang 1, trang ký, hai trang cuối, tối đa 6 trang) trong <Mark>pages</Mark>, mỗi trang kèm các dòng chữ của lớp text với <Mark>id</Mark> và khung theo phần trăm trang; bản scan gửi <Mark>lines</Mark> rỗng. Ảnh trang gửi kèm theo đúng thứ tự trong <Mark>pages</Mark>. Muốn Trát dựng sẵn chữ ghi số, ngày thì gửi thêm <Mark>issueNumber</Mark> (phần số), <Mark>issueDate</Mark> (năm-tháng-ngày) và <Mark>docType</Mark>; không gửi thì Trát vẫn tìm chỗ ghi và gợi ý thể thức.</>,
    request: `POST /v1/chat/completions
{
  "model": "trat-sign-layout",
  "messages": [{
    "role": "user",
    "content": [
      {"type": "text", "text": "<du_lieu>{\\"fileRole\\": \\"MAIN\\", \\"pageCount\\": 6, \\"signers\\": [], \\"pages\\": [{\\"page\\": 1, \\"hasText\\": true, \\"lines\\": [{\\"id\\": \\"p1.l5\\", \\"text\\": \\"Số:\\", \\"box\\": [16.4, 13.4, 18.9, 14.9]}, ...]}, ...]}</du_lieu>"},
      {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,..."}}
    ]
  }]
}`,
    receive: <>Các trường dòng trả <Mark>id</Mark> của dòng đã gửi; <Mark>zones</Mark> là các vùng nên đặt chữ ký, con dấu..., khung theo phần trăm trang. <Mark>fill</Mark> là chỗ ghi số và ngày ban hành trên trang đầu.</>,
    fields: [['numberLine', 'Dòng số ký hiệu'], ['dateLine', 'Dòng ngày ban hành'], ['endMark', 'Dòng có dấu kết thúc "./."'], ['recipientsLine', 'Dòng "Nơi nhận"'], ['signBlocks[]', 'Khối chữ ký: titleLines là các dòng chức vụ, nameLine là dòng họ tên, signerIndex trỏ vào signers'], ['zones[]', 'Vùng đặt: page, kind (SIGN, STAMP, NUMBER, DATE, INITIAL, ATTACH_REF), box, confidence'], ['initialLine', 'Dòng nên ký nháy'], ['scanned', 'Vùng số, ngày, chữ ký, con dấu trên trang không có lớp text'], ['confidence', 'Độ tin cậy chung'], ['fill.number, fill.date', 'Dòng số, dòng ngày tách thành từng chỗ trống trong slots: NUMBER, SYMBOL (ký hiệu in dở), PLACE, DAY, MONTH, YEAR; văn bản không có dòng thì là NUMBER_LINE, DATE_LINE (cả dòng). Mỗi chỗ có box, baseline (đường chân chữ), current (chữ đang có), filled (đã có, chỉ ghi khi gửi tên chỗ đó trong edit), prefix (chữ in sẵn ngay trước chỗ trống), text (chữ sẽ ghi, đã thêm số 0). font là phông, cỡ, kiểu, màu của chữ in trên dòng; hints là chỗ lệch thể thức'], ['fill.writes', 'Các chữ sẽ ghi: key, text, box, baseline, font, align']],
    example: `{
  "numberLine": "p1.l5",
  "dateLine": "p1.l7",
  "signBlocks": [{"titleLines": ["p6.l29", "p6.l31"], "nameLine": "p6.l43", "signerIndex": null, "role": "MAIN"}],
  "endMark": "p6.l27",
  "recipientsLine": "p6.l28",
  "zones": [
    {"page": 6, "kind": "SIGN", "box": [57.8, 59.64, 82.09, 67.85], "confidence": 0.99},
    {"page": 6, "kind": "STAMP", "box": [50.82, 56.42, 69.18, 69.67], "confidence": 0.983},
    ...
  ],
  "initialLine": "p6.l27",
  "confidence": 0.85,
  "fill": {
    "number": {"source": "model", "line": false, "font": {"family": "Times New Roman", "size": 13, "italic": false},
               "slots": {"NUMBER": {"box": [28.79, 14.83, 32.73, 16.82], "baseline": 16.38, "current": "", "filled": false,
                                    "text": "05"}}, "hints": []},
    "date": {"source": "model", "line": false, "font": {"family": "Times New Roman", "size": 13, "italic": true},
             "slots": {"DAY": {"box": [68.82, 15.14, 72.5, 16.85], "baseline": 16.38, "current": "…", "filled": false, "text": "15"},
                       "MONTH": {...}, "YEAR": {"prefix": "20", "text": "26", ...}}, "hints": []},
    "writes": [{"key": "NUMBER", "text": "05", "box": [28.79, 14.83, 32.73, 16.82], "baseline": 16.38, "align": "right"}, ...],
    "errors": []
  }
}`,
  },
}

function Mark({ children }: { children: ReactNode }) {
  return <code className="ink-glow measured rounded-[4px] px-1.5 py-px text-[13px] font-medium">{children}</code>
}

const TOPICS = [
  { group: 'Bắt đầu', items: [{ id: 'connect', name: 'Kết nối' }, { id: 'request', name: 'Gửi request' }] },
  { group: 'Model', items: MODELS.map((m) => ({ id: m.id, name: m.id })) },
  { group: 'Tải về', items: [{ id: 'base-models', name: 'Model gốc' }] },
]

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="space-y-3.5"><h2>{title}</h2>{children}</section>
}

function FieldTable({ rows }: { rows: [string, string][] }) {
  return (
    <Card className="overflow-hidden">
      <table className="w-full border-collapse text-left">
        <thead>
          <tr className="border-b border-border bg-card text-xs text-muted-foreground">
            <th className="w-52 py-2 pl-3.5 font-medium">Trường</th>
            <th className="py-2 pr-3.5 font-medium">Ý nghĩa</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([key, meaning]) => (
            <tr key={key} className="border-b border-border last:border-0">
              <td className="measured py-2.5 pl-3.5 align-top text-[13px]">{key}</td>
              <td className="py-2.5 pr-3.5 text-sm">{meaning}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}

function BaseList({ only }: { only?: ModelId }) {
  const list = BASES.filter((b) => !only || b.models.includes(only))
  return (
    <div className="space-y-2.5">
      {list.map((b) => (
        <Card key={b.name} className="flex items-start gap-3 px-4 py-3">
          <div className="min-w-0 flex-1">
            <p className="measured text-[13px] font-medium">{b.name}</p>
            <p className="text-xs text-muted-foreground">{b.by}, giấy phép {b.license}</p>
            {!only && <p className="mt-1.5 text-sm">{b.note}</p>}
          </div>
          <a href={b.url} target="_blank" rel="noreferrer" aria-label={`Tải ${b.name} từ trang gốc`} title="Mở trang gốc để tải"
            className="press grid size-8 shrink-0 place-items-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-primary">
            <Download className="size-4" aria-hidden />
          </a>
        </Card>
      ))}
    </div>
  )
}

function ModelPage({ id }: { id: ModelId }) {
  const doc = DOCS[id]
  const { data } = useLoad('models', loaders.models)
  const info = data?.find((m) => m.id === id)
  return (
    <>
      <div className="flex items-baseline gap-2.5">
        <BrandName as="h1" className="text-5xl leading-14">{id}</BrandName>
        {info?.active && <Badge mono>{info.active}</Badge>}
      </div>
      <p className="text-base leading-[26px]">{doc.lead}</p>
      <Section title="Gửi gì">
        <p className="text-[15px] leading-6">{doc.send}</p>
        <CodeBlock copy={doc.request}>{doc.request}</CodeBlock>
      </Section>
      <Section title="Nhận gì">
        <p className="text-[15px] leading-6">{doc.receive}</p>
        <FieldTable rows={doc.fields} />
        <p className="text-[15px] leading-6">Ví dụ với công văn 686:</p>
        <CodeBlock copy={doc.example}>{doc.example}</CodeBlock>
      </Section>
      {info && (
        <Section title="Cách hoạt động">
          <ol className="space-y-3">
            {info.pipeline.map((step, i) => (
              <li key={i} className="flex gap-3 text-[15px] leading-6">
                <span className="measured grid size-6 shrink-0 place-items-center rounded-full step-ring text-xs font-medium">{i + 1}</span>
                <span>{step}</span>
              </li>
            ))}
          </ol>
        </Section>
      )}
    </>
  )
}

function Connect() {
  const base = `${window.location.origin}/v1`
  const config = `Nhà cung cấp   Tùy chỉnh (chuẩn API của OpenAI)
Base URL       ${base}
API key        key tạo ở trang API key
Model          trat-ocr, trat-extract, trat-classify, trat-sign-layout, trat-related, trat-search, trat-route, trat-summary, trat-draft, trat-retention, trat-form, trat-chat`
  return (
    <>
      <h1>Kết nối</h1>
      <p className="text-base leading-[26px]">Trát nói chuẩn API của OpenAI, nên hệ thống nào gọi được OpenAI thì gọi được Trát: đổi base URL sang Trát, dùng key tạo ở trang API key, rồi chọn model trat-* cho từng tác vụ.</p>
      <Section title="Khai báo nhà cung cấp">
        <p className="text-[15px] leading-6">Ở trang quản trị, thêm nhà cung cấp Tùy chỉnh với các giá trị sau:</p>
        <CodeBlock copy={base}>{config}</CodeBlock>
      </Section>
      <Section title="Key">
        <p className="text-[15px] leading-6">Gửi key trong header <Mark>Authorization: Bearer &lt;key&gt;</Mark>. Mỗi hệ thống nên có một key riêng để xem được tần suất sử dụng và thu hồi riêng.</p>
      </Section>
      <Section title="Chạy không cần mạng">
        <p className="text-[15px] leading-6">Mọi model chạy trên máy chủ của Trát, không gọi ra ngoài; văn bản gửi lên không rời máy chủ.</p>
      </Section>
    </>
  )
}

function Request() {
  const shape = `POST /v1/chat/completions
Authorization: Bearer <key>
{
  "model": "trat-extract",
  "messages": [{"role": "user", "content": "<du_lieu>{...}</du_lieu>"}]
}

200
{
  "choices": [{"message": {"role": "assistant", "content": "{...}"}}]
}`
  return (
    <>
      <h1>Gửi request</h1>
      <p className="text-base leading-[26px]">Mọi request gửi tới <Mark>/v1/chat/completions</Mark>. Với mười model đọc văn bản (trat-ocr, trat-extract, trat-classify, trat-sign-layout, trat-related, trat-search, trat-route, trat-summary, trat-draft, trat-retention), request là một tin nhắn user: dữ liệu của tác vụ là một JSON đặt giữa thẻ <Mark>{'<du_lieu>'}</Mark> và <Mark>{'</du_lieu>'}</Mark>, ảnh trang (nếu model cần) gửi kèm dạng <Mark>image_url</Mark>. trat-form và trat-chat thì nhận cuộc trò chuyện như gọi một model thường, xem mục của từng model.</p>
      <CodeBlock>{shape}</CodeBlock>
      <Section title="Đọc kết quả">
        <p className="text-[15px] leading-6">Kết quả nằm trong <Mark>choices[0].message.content</Mark>. Với bốn model đọc văn bản, đó là chuỗi JSON theo khuôn của từng model (xem mục Model ở cột trái), và tin nhắn system, nếu có, bị bỏ qua. trat-form trả JSON theo khuôn bạn gửi, còn trat-chat trả câu trả lời hay lời gọi công cụ.</p>
      </Section>
      <Section title="Lỗi">
        <p className="text-[15px] leading-6">Sai hay thiếu key trả 401; sai tên model trả 400 kèm <Mark>error.message</Mark> nói rõ chỗ sai. Dữ liệu thiếu trường nào thì trường kết quả tương ứng là null.</p>
      </Section>
    </>
  )
}

export function DocsPage() {
  const { topic = 'connect' } = useParams()
  const model = MODELS.find((m) => m.id === topic)?.id
  // vệt đỏ của mục đang mở trượt sang mục mới
  const { box, pill } = useSlidePill<HTMLElement>('a[aria-current="page"]', topic, { radius: 6 })
  return (
    <div className="grid flex-1 lg:grid-cols-[264px_minmax(0,1fr)]">
      <nav ref={box} aria-label="Mục lục Docs" className="relative space-y-6 border-r border-border px-4 py-6 max-lg:border-r-0 max-lg:border-b">
        <span {...pill} className="slide-pill side-glow" />
        {TOPICS.map((g) => (
          <div key={g.group} className="space-y-0.5">
            <p className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">{g.group}</p>
            {g.items.map((item) => (
              <NavLink key={item.id} to={`/docs/${item.id}`}
                className={({ isActive }) => cx('relative flex h-[34px] items-center rounded-md px-2.5 text-sm no-underline focus-visible:outline-2 focus-visible:outline-primary', isActive ? 'font-medium text-foreground' : 'hover:bg-muted', g.group === 'Model' && 'measured text-[13px]')}>
                {item.name}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      <div className="flex min-w-0 gap-14 px-12 max-md:px-4">
        <article key={topic} className="page-enter w-full max-w-[744px] min-w-0 space-y-8 pt-10 pb-14 short:pt-7">
          {topic === 'connect' && <Connect />}
          {topic === 'request' && <Request />}
          {model && <ModelPage key={model} id={model} />}
          {topic === 'base-models' && (
            <>
              <h1>Model gốc</h1>
              <p className="text-base leading-[26px]">Các model nền Trát dựa vào để train. Nút tải mở trang chính thức của từng model; giấy phép của model nào áp cho model đó.</p>
              <BaseList />
            </>
          )}
        </article>
        {model && (
          <aside className="w-[280px] shrink-0 space-y-3 pt-10 max-xl:hidden short:pt-7">
            <h2 className="text-[15px]">Model gốc</h2>
            <BaseList only={model} />
          </aside>
        )}
      </div>
    </div>
  )
}
