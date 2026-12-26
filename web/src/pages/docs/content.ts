// Nội dung trang Docs của từng model: gửi gì, nhận gì, chỗ hay vướng, và một lượt gọi thật làm ví dụ (chữ dài đã cắt, chỗ cắt có dấu ba chấm).
// Viết theo server/provider.py: đổi cách máy chủ nhận hay trả thì sửa cả ở đây. Không ghi điểm đo hay thời gian chạy vào tệp này, trang Docs lấy hai thứ đó
// từ /api/models và /api/stats để khỏi lạc hậu khi phát hành bản mới.
import type { ModelId } from '../../api'

// tên, kiểu, 'cần' khi bắt buộc, lời giải thích
export type Param = [string, string, 'cần' | '', string]
export type ModelDoc = {
  lead: string
  takes: string
  gives: string
  // các bước của một lượt hỏi, chỉ trat-chat có
  flow?: string[]
  send: Param[]
  getLead?: string
  get: Param[]
  notes: string[]
  request: Record<string, unknown> | null
  // JSON đặt giữa hai thẻ <du_lieu>; null khi model không dùng thẻ này
  data: Record<string, unknown> | null
  response: Record<string, unknown> | null
  // trat-chat gọi hai lượt: tên khung, chú thích, JSON
  turns?: [string, string, Record<string, unknown>][]
}

export const MODEL_DOCS: Record<ModelId, ModelDoc> = {
  'trat-ocr': {
    lead: 'Đọc chữ trên ảnh trang quét hay ảnh chụp, trả chữ của từng trang theo thứ tự đọc.',
    takes: 'Ảnh PNG, JPEG',
    gives: 'Chữ của từng trang',
    send: [
      ['image_url', 'ảnh', 'cần', 'Ảnh của một trang, dạng data:image/jpeg;base64. Mỗi trang một ảnh, gửi được nhiều ảnh trong một request.'],
      [
        '<du_lieu>',
        'thẻ',
        '',
        'Để trống giữa hai thẻ cũng được. Có thẻ này thì kết quả là JSON, không có thì Trát trả chữ thuần, các trang cách nhau một dòng trống.',
      ],
    ],
    get: [
      ['pages[].no', 'số', '', 'Thứ tự của ảnh trong request, đếm từ 1.'],
      ['pages[].text', 'chữ', '', 'Chữ của trang, mỗi hàng một dòng. Hai cột nằm cùng hàng, như tên cơ quan và quốc hiệu, nối bằng dấu |.'],
      ['pages[].quality', 'GOOD, BLANK', '', 'BLANK là trang không đọc được chữ nào.'],
    ],
    notes: [
      'Trát không tải ảnh từ địa chỉ web. Gửi đường link thì nhận lỗi 400, phải gửi dữ liệu ảnh dạng data:image.',
      'Gửi lại một trang trong 30 phút thì nhận ngay kết quả cũ, không phải chờ đọc lại.',
    ],
    request: {
      model: 'trat-ocr',
      messages: [
        {
          role: 'user',
          content: [{ type: 'text', text: '<du_lieu>…</du_lieu>' }, { type: 'image_url', image_url: { url: 'data:image/jpeg;base64,…' } }],
        },
      ],
    },
    data: {},
    response: {
      pages: [
        {
          no: 1,
          text: 'TTĐT\nTHỦ TƯỚNG CHÍNH PHỦ CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nĐộc lập - Tự do - Hạnh phúc\nSố: 157/CĐ-TTg | Hà Nội, ngày 04 tháng 9 năm 2025\nCÔNG ĐIỆN\nVề vụ cháy bãi trông giữ xe dưới gầm cầu Vĩnh Tuy, thành phố Hà Nội\nHỎA TỐC\nTHỦ TƯỚNG CHÍNH PHỦ điện:\nCỔNG THÔNG TIN ĐIÊN TỬ CHÍNH PHỦ - Bộ trưởng các…',
          quality: 'GOOD',
        },
      ],
    },
  },
  'trat-extract': {
    lead: 'Đọc chữ của một văn bản rồi trả các thông tin cần để vào sổ: số ký hiệu, ngày ban hành, trích yếu, người ký.',
    takes: 'Chữ của văn bản',
    gives: 'Số, ngày, trích yếu, người ký',
    send: [
      ['text', 'chữ', 'cần', 'Chữ của cả văn bản, lấy từ lớp chữ của PDF hay từ trat-ocr.'],
      ['catalogs.docTypes', 'danh sách', '', 'Các loại văn bản cơ quan dùng, để loại văn bản trả về khớp danh mục.'],
    ],
    getLead: 'Mỗi trường là một object: value là giá trị, confidence là độ chắc từ 0 tới 1, reason là lý do chọn. Chắc dưới 50% thì cả trường là null.',
    get: [
      ['symbolNumber', 'object', '', 'Số ký hiệu.'],
      ['documentDate', 'object', '', 'Ngày ban hành, dạng năm-tháng-ngày.'],
      ['docType', 'object', '', 'Loại văn bản.'],
      ['abstractText', 'object', '', 'Trích yếu.'],
      ['signerName', 'object', '', 'Họ tên người ký.'],
      ['signerTitle', 'object', '', 'Chức vụ người ký.'],
      ['issuingOrgName', 'object', '', 'Cơ quan ban hành.'],
      ['parentOrgName', 'object', '', 'Cơ quan chủ quản.'],
      ['urgency', 'object', '', 'Độ khẩn.'],
      ['secrecy', 'object', '', 'Độ mật.'],
    ],
    notes: [
      'Người ký nằm ở trang ký, nên cắt bớt phần cuối văn bản thì signerName và signerTitle sẽ là null.',
      'Chữ không giống văn bản hành chính, không có quốc hiệu, dòng Số hay tên loại, thì mọi trường là null.',
    ],
    request: { model: 'trat-extract', messages: [{ role: 'user', content: '<du_lieu>…</du_lieu>' }] },
    data: {
      text: 'THỦ TƯỚNG CHÍNH PHỦ | CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nĐộc lập - Tự do - Hạnh phúc\nSố: 1658/QĐ-TTg | Hà Nội, ngày 26 tháng 8 năm 2026\nQUYẾT ĐỊNH\nVề việc giải thể Hội đồng Quốc gia về Khoa học, Công nghệ và Đổi mới sáng tạo\nĐiều 1. Giải thể Hội đồng Quốc gia về Khoa học, Công nghệ và Đổi mới sáng tạo.\nTHỦ TƯỚNG\nLê Minh Hưng',
      catalogs: { docTypes: ['Quyết định', 'Công văn', 'Công điện'] },
    },
    response: {
      issuingOrgName: { value: 'THỦ TƯỚNG CHÍNH PHỦ', confidence: 0.8, reason: 'Tên cơ quan ở góc trên bên trái, dòng cuối trước số ký hiệu' },
      parentOrgName: null,
      symbolNumber: { value: '1658/QĐ-TTg', confidence: 0.992, reason: 'Dòng số ký hiệu ở phần đầu văn bản' },
      documentDate: { value: '2026-08-26', confidence: 0.992, reason: 'Dòng ngày: ngày 26 tháng 8 năm 2026' },
      docType: { value: 'Quyết định', confidence: 0.9, reason: 'Phần đầu văn bản có dòng tên loại văn bản' },
      abstractText: {
        value: 'Về việc giải thể Hội đồng Quốc gia về Khoa học, Công nghệ và Đổi mới sáng tạo',
        confidence: 0.989,
        reason: 'Dòng trích yếu dưới tên loại văn bản',
      },
      signerName: { value: 'Lê Minh Hưng', confidence: 0.987, reason: 'Họ tên ở khối chữ ký' },
      signerTitle: { value: 'THỦ TƯỚNG', confidence: 0.8, reason: 'Dòng chức vụ ngay trên họ tên người ký' },
      urgency: { value: 'Thường', confidence: 0.6, reason: 'Không thấy dấu mức khẩn, mức mật' },
      secrecy: { value: 'Thường', confidence: 0.6, reason: 'Không thấy dấu mức khẩn, mức mật' },
    },
  },
  'trat-classify': {
    lead: 'Gợi ý loại văn bản, lĩnh vực, độ khẩn, độ mật cho văn bản đang soạn, dựa vào trích yếu hay cả dự thảo.',
    takes: 'Trích yếu, dự thảo',
    gives: 'Loại, lĩnh vực, độ khẩn, độ mật',
    send: [
      ['abstract', 'chữ', '', 'Trích yếu. Phải có trích yếu hay dự thảo, thiếu cả hai thì mọi trường là null.'],
      ['text', 'chữ', '', 'Chữ của dự thảo. Có dự thảo thì Trát mới thấy dấu khẩn, dấu mật, và chọn loại văn bản chắc hơn.'],
      ['catalogs.docTypes', 'danh sách', '', 'Các loại văn bản cơ quan dùng.'],
      ['catalogs.fields', 'danh sách', '', 'Các lĩnh vực của cơ quan. Không gửi thì field luôn là null.'],
    ],
    getLead: 'Mỗi trường là một object: value là giá trị, confidence là độ chắc từ 0 tới 1, reason là lý do chọn.',
    get: [
      ['docType', 'object', '', 'Loại văn bản.'],
      ['field', 'object', '', 'Lĩnh vực, chỉ chọn trong danh sách đã gửi.'],
      ['urgency', 'object', '', 'Độ khẩn.'],
      ['secrecy', 'object', '', 'Độ mật.'],
      ['abstractText', 'null', '', 'Luôn null, vì trích yếu do người soạn nhập.'],
    ],
    notes: ['Độ khẩn, độ mật là Thường với độ chắc 60% nghĩa là Trát không thấy dấu nào, chưa chắc văn bản không khẩn.'],
    request: { model: 'trat-classify', messages: [{ role: 'user', content: '<du_lieu>…</du_lieu>' }] },
    data: {
      abstract: 'Về vụ cháy bãi trông giữ xe dưới gầm cầu Vĩnh Tuy, thành phố Hà Nội',
      text: 'HỎA TỐC\nTHỦ TƯỚNG CHÍNH PHỦ | CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 157/CĐ-TTg | Hà Nội, ngày 04 tháng 9 năm 2025\nCÔNG ĐIỆN\nVề vụ cháy bãi trông giữ xe dưới gầm cầu Vĩnh Tuy, thành phố Hà Nội\nThủ tướng Chính phủ yêu cầu:\n1. Bộ Xây dựng chủ trì, phối hợp với Ủy ban nhân dân thành phố Hà Nội rà soát các bãi trông giữ xe dưới gầm cầu, báo cáo Thủ tướng Chính phủ trước ngày 15 tháng 9 năm 2025.\n2. Bộ Công an chỉ đạo điều tra nguyên nhân vụ cháy, xử lý nghiêm vi phạm.',
      catalogs: { docTypes: ['Công văn', 'Quyết định', 'Công điện'], fields: ['Tổ chức cán bộ', 'Phòng cháy, chữa cháy', 'Đào tạo'] },
    },
    response: {
      docType: { value: 'Công điện', confidence: 0.9, reason: 'Phần đầu văn bản có dòng tên loại văn bản' },
      field: { value: 'Phòng cháy, chữa cháy', confidence: 0.931, reason: 'Tên trong danh sách gần nghĩa nhất với trích yếu (cosine 0,61)' },
      urgency: { value: 'Hỏa tốc', confidence: 0.85, reason: 'Phần đầu văn bản có dấu HỎA TỐC' },
      secrecy: { value: 'Thường', confidence: 0.6, reason: 'Không thấy dấu mức khẩn, mức mật' },
      abstractText: null,
    },
  },
  'trat-summary': {
    lead: 'Tóm tắt một văn bản để đọc nhanh, kèm các việc được giao và thời hạn của từng việc.',
    takes: 'Chữ của văn bản',
    gives: 'Tóm tắt, việc và thời hạn',
    send: [
      ['text', 'chữ', 'cần', 'Chữ của văn bản.'],
      ['docType, symbolNumber', 'chữ', '', 'Loại và số ký hiệu, dùng để viết câu mở.'],
      ['documentDate', 'ngày', '', 'Ngày ban hành, dạng năm-tháng-ngày.'],
      ['issuingOrg, abstract', 'chữ', '', 'Cơ quan ban hành và trích yếu. Thiếu trường nào thì câu mở thiếu phần ấy.'],
    ],
    get: [
      ['summary', 'chữ', '', 'Câu mở cộng một hai câu nội dung chính, dài nhất 600 ký tự.'],
      ['keyPoints', 'danh sách', '', 'Nhiều nhất bốn ý chính.'],
      ['actions[].text', 'chữ', '', 'Cơ quan và việc được giao, lấy nguyên chữ của văn bản. Nhiều nhất tám việc.'],
      ['actions[].deadline', 'ngày hay null', '', 'Thời hạn, luôn là ngày có ghi trong văn bản. Việc có hạn đứng trước.'],
    ],
    notes: ['Phần việc và thời hạn không qua Gemma. Khi Gemma không trả lời, request vẫn thành công và vẫn có câu mở cùng các việc.'],
    request: { model: 'trat-summary', messages: [{ role: 'user', content: '<du_lieu>…</du_lieu>' }] },
    data: {
      docType: 'Công điện',
      symbolNumber: '157/CĐ-TTg',
      documentDate: '2025-09-04',
      issuingOrg: 'Thủ tướng Chính phủ',
      abstract: 'Về vụ cháy bãi trông giữ xe dưới gầm cầu Vĩnh Tuy, thành phố Hà Nội',
      text: 'HỎA TỐC\nTHỦ TƯỚNG CHÍNH PHỦ | CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 157/CĐ-TTg | Hà Nội, ngày 04 tháng 9 năm 2025\nCÔNG ĐIỆN\nVề vụ cháy bãi trông giữ xe dưới gầm cầu Vĩnh Tuy, thành phố Hà Nội\nThủ tướng Chính phủ yêu cầu:\n1. Bộ Xây dựng chủ trì, phối hợp với Ủy ban nhân dân thành phố Hà Nội rà soát các bãi trông giữ xe dưới gầm cầu, báo cáo Thủ tướng Chính phủ trước ngày 15 tháng 9 năm 2025.\n2. Bộ Công an chỉ đạo điều tra nguyên nhân vụ cháy, xử lý nghiêm vi phạm.',
    },
    response: {
      summary: 'Công điện số 157/CĐ-TTg ngày 04/09/2025 của Thủ tướng Chính phủ về vụ cháy bãi trông giữ xe dưới gầm cầu Vĩnh Tuy, thành phố Hà Nội. Thủ tướng Chính phủ yêu cầu Bộ Xây dựng và Ủy ban nhân dân thành phố Hà Nội rà soát bãi trông giữ xe dưới gầm cầu Vĩnh Tuy. Bộ Công an chỉ đạo điều tra nguyên nhân vụ cháy và xử lý vi phạm.',
      keyPoints: [
        'Bộ Xây dựng phối hợp UBND thành phố Hà Nội rà soát bãi trông giữ xe dưới gầm cầu.',
        'Báo cáo kết quả rà soát trước ngày 15 tháng 9 năm 2025.',
        'Bộ Công an chỉ đạo điều tra nguyên nhân vụ cháy.',
        'Xử lý nghiêm các vi phạm liên quan đến vụ cháy.',
      ],
      actions: [
        {
          text: 'Bộ Xây dựng chủ trì, phối hợp với Ủy ban nhân dân thành phố Hà Nội rà soát các bãi trông giữ xe dưới gầm cầu, báo cáo Thủ tướng Chính phủ trước ngày 15 tháng 9 năm 2025',
          deadline: '2025-09-15',
        },
        { text: 'Bộ Công an chỉ đạo điều tra nguyên nhân vụ cháy, xử lý nghiêm vi phạm', deadline: null },
      ],
    },
  },
  'trat-sign-layout': {
    lead: 'Tìm chỗ đặt chữ ký, con dấu, số, ngày, ký nháy trên văn bản chưa ký, và chỉ ra các dòng làm mốc như dòng số, nơi nhận.',
    takes: 'Ảnh trang và dòng chữ',
    gives: 'Vùng ký, đóng dấu, ghi số',
    send: [
      ['image_url', 'ảnh', 'cần', 'Ảnh từng trang, theo thứ tự của pages. Nên gửi trang đầu, trang ký và hai trang cuối.'],
      ['pages[].page', 'số', 'cần', 'Số trang trong văn bản.'],
      ['pages[].lines[]', 'danh sách', '', 'Dòng chữ của trang: id, text, box. Bản quét thì để rỗng và đặt hasText là false.'],
      ['pageCount', 'số', '', 'Tổng số trang của văn bản.'],
      ['signers', 'danh sách', '', 'Họ tên người ký, để khối chữ ký trỏ được tới từng người.'],
      ['issueNumber, issueDate', 'chữ', '', 'Số và ngày sẽ ghi. Có gửi thì Trát dựng sẵn chữ để ghi lên văn bản.'],
    ],
    get: [
      ['zones[]', 'danh sách', '', 'Vùng nên đặt: page, kind, box, confidence. box là trái, trên, phải, dưới, tính theo phần trăm trang.'],
      ['signBlocks[]', 'danh sách', '', 'Khối chữ ký: các dòng chức vụ, dòng họ tên, người ký.'],
      ['numberLine, dateLine', 'id dòng', '', 'Dòng số và dòng ngày, trả lại id đã gửi.'],
      ['endMark, recipientsLine', 'id dòng', '', 'Dòng có dấu kết thúc và dòng Nơi nhận.'],
      ['initialLine', 'id dòng', '', 'Dòng nên ký nháy.'],
      ['fill', 'object', '', 'Các chỗ ghi số, ngày, tháng, năm trên trang đầu, kèm chữ sẽ ghi.'],
    ],
    notes: [
      'kind gồm SIGN là chữ ký, STAMP là con dấu, NUMBER là ô số, DATE là ô ngày, INITIAL là ký nháy, ATTACH_REF là dòng Kèm theo.',
      'Gửi văn bản trước khi ký. Văn bản đã có chữ ký số thì chỗ trống không còn nữa.',
    ],
    request: {
      model: 'trat-sign-layout',
      messages: [
        {
          role: 'user',
          content: [{ type: 'text', text: '<du_lieu>…</du_lieu>' }, { type: 'image_url', image_url: { url: 'data:image/jpeg;base64,…' } }],
        },
      ],
    },
    data: {
      fileRole: 'MAIN',
      pageCount: 6,
      signers: [],
      pages: [{ page: 1, hasText: true, lines: [{ id: 'p1.l5', text: 'Số:', box: [16.4, 13.4, 18.9, 14.9] }, '… các dòng khác'] }, '… trang 6'],
    },
    response: {
      zones: [
        { page: 6, kind: 'INITIAL', box: [35.02, 48.07, 39.54, 49.84], confidence: 0.462 },
        { page: 6, kind: 'STAMP', box: [50.82, 56.42, 69.18, 69.67], confidence: 0.983 },
        { page: 6, kind: 'SIGN', box: [57.8, 59.64, 82.09, 67.85], confidence: 0.99 },
      ],
      numberLine: 'p1.l5',
      dateLine: 'p1.l7',
      endMark: 'p6.l27',
      initialLine: 'p6.l27',
      confidence: 0.85,
    },
  },
  'trat-form': {
    lead: 'Đọc chữ của một biểu mẫu rồi điền các trường theo khuôn JSON gửi kèm.',
    takes: 'Chữ của biểu mẫu, khuôn',
    gives: 'Các trường theo khuôn',
    send: [
      ['messages', 'danh sách', 'cần', 'Một tin nhắn user gồm lời dặn trường nào lấy ở đâu và chữ của biểu mẫu.'],
      ['response_format', 'JSON schema', 'cần', 'Khuôn các trường cần điền. Khoá nào cũng phải nằm trong required thì mới được điền đủ.'],
      ['enum', 'danh sách', '', 'Đặt trong schema cho trường chỉ nhận một số giá trị, như mã quốc gia. Trát không điền giá trị ngoài danh sách.'],
      [
        'chat_template_kwargs',
        'object',
        '',
        '{"enable_thinking": false} thì Gemma điền ngay. Bỏ trống thì nó suy nghĩ trước rồi mới điền, chờ lâu hơn nhiều nhưng ít sai hơn một chút.',
      ],
    ],
    get: [
      ['content', 'JSON', '', 'JSON theo khuôn đã gửi, khoá nào có trong khuôn thì có trong kết quả.'],
      ['trường bỏ trống', 'null', '', 'Biểu mẫu không ghi thì Trát trả null, không đoán.'],
    ],
    notes: [
      'Trát không đọc ảnh ở model này. Biểu mẫu quét thì gọi trat-ocr trước, rồi đưa chữ vào.',
      'Khuôn càng nhiều trường thì chờ càng lâu, vì Gemma viết ra từng giá trị.',
    ],
    request: {
      model: 'trat-form',
      messages: [
        {
          role: 'user',
          content: 'Điền các trường của đơn đăng ký, ngày viết dạng năm-tháng-ngày, không ghi thì để null.\n<du_lieu>ĐƠN ĐĂNG KÝ THAM DỰ HỘI NGHỊ\nĐơn vị: Trung tâm Lưu trữ tỉnh Hòa An\nThời gian: từ ngày 12/3/2027 đến ngày 13/3/2027</du_lieu>',
        },
      ],
      response_format: {
        type: 'json_schema',
        json_schema: {
          name: 'don',
          schema: {
            type: 'object',
            properties: { organization: { type: ['string', 'null'] }, startDate: { type: ['string', 'null'] } },
            required: ['organization', 'startDate'],
          },
        },
      },
      chat_template_kwargs: { enable_thinking: false },
    },
    data: null,
    response: { organization: 'Trung tâm Lưu trữ tỉnh Hòa An', startDate: '2027-03-12' },
  },
  'trat-related': {
    lead: 'Chọn trong danh sách gửi lên những văn bản cùng vụ việc, cùng chủ đề với văn bản đang xem.',
    takes: 'Một văn bản, nhiều ứng viên',
    gives: 'Nhiều nhất 5 văn bản',
    send: [
      ['doc.abstract', 'chữ', 'cần', 'Trích yếu của văn bản đang xem. Thiếu thì danh sách trả về rỗng.'],
      ['doc.issuingOrg', 'chữ', '', 'Cơ quan ban hành.'],
      ['doc.text', 'chữ', '', 'Đoạn đầu nội dung, để Trát biết văn bản này trả lời, thay thế hay căn cứ văn bản nào.'],
      ['candidates[].id', 'chữ', 'cần', 'Mã của ứng viên, Trát trả lại y nguyên.'],
      ['candidates[].abstract', 'chữ', 'cần', 'Trích yếu. Ứng viên không có trích yếu thì bị bỏ qua.'],
      ['candidates[].symbolNumber, org', 'chữ', '', 'Số ký hiệu và cơ quan ban hành.'],
    ],
    get: [
      ['items[].id', 'chữ', '', 'Mã của văn bản được chọn. Nhiều nhất năm văn bản, liên quan nhiều đứng trước.'],
      ['items[].linkType', 'chữ', '', 'REPLY là trả lời, REPLACE là thay thế, AMEND là sửa đổi, BASIS là căn cứ, còn lại là RELATED.'],
      ['items[].confidence', 'số', '', 'Mức liên quan, từ 0 tới 1.'],
      ['items[].reason', 'chữ', '', 'Lý do ngắn.'],
    ],
    notes: [
      'Danh sách rỗng nghĩa là không ứng viên nào đủ gần, request không lỗi.',
      'Trát chỉ chọn trong danh sách gửi lên. Ứng dụng tự tìm trước khoảng 12 văn bản có trích yếu giống nhất.',
    ],
    request: { model: 'trat-related', messages: [{ role: 'user', content: '<du_lieu>…</du_lieu>' }] },
    data: {
      doc: {
        symbolNumber: '293/2025/NĐ-CP',
        abstract: 'Quy định mức lương tối thiểu đối với người lao động làm việc theo hợp đồng lao động',
        issuingOrg: 'Chính phủ',
        date: '2025-11-10',
        type: 'Nghị định',
      },
      candidates: [
        {
          id: '220166',
          symbolNumber: '399/2026/NĐ-CP',
          abstract: 'Quy định mức lương tối thiểu đối với người lao động làm việc theo hợp đồng lao động',
          date: '2026-11-02',
          org: 'Chính phủ',
        },
        {
          id: '220340',
          symbolNumber: '418/2026/NĐ-CP',
          abstract: 'Sửa đổi, bổ sung một số điều của Nghị định số 143/2024/NĐ-CР ngày 01 tháng 11 năm 2024 của Chính phủ quy định về bảo hiểm tai nạn lao động theo hình thức tự nguyện đối với người lao động làm việc không theo hợp đồng lao động',
          date: '2026-11-20',
          org: 'Chính phủ',
        },
      ],
    },
    response: { items: [{ id: '220166', linkType: 'RELATED', reason: 'Cùng vụ việc, chủ đề theo trích yếu (độ liên quan 1,00)', confidence: 0.999 }] },
  },
  'trat-route': {
    lead: 'Gợi ý phòng ban hay cán bộ nên chủ trì, phối hợp xử lý một văn bản đến.',
    takes: 'Một văn bản, các nơi có thể nhận',
    gives: 'Nơi chủ trì, phối hợp',
    send: [
      ['doc.abstract', 'chữ', 'cần', 'Trích yếu của văn bản đến.'],
      ['doc.issuingOrg, docType', 'chữ', '', 'Cơ quan gửi và loại văn bản.'],
      ['candidates[].id, name', 'chữ', 'cần', 'Mã và tên của phòng ban hay cán bộ.'],
      ['candidates[].duties', 'chữ', '', 'Chức năng, nhiệm vụ. Ghi càng rõ thì gợi ý càng sát.'],
      ['history[]', 'danh sách', '', 'Số lần mỗi nơi từng chủ trì văn bản của cơ quan gửi này: id, count.'],
    ],
    get: [
      ['items[].id', 'chữ', '', 'Mã của nơi được gợi ý, nhiều nhất ba nơi.'],
      ['items[].role', 'chữ', '', 'PRIMARY là chủ trì, COORDINATE là phối hợp.'],
      ['items[].confidence', 'số', '', 'Phần điểm của nơi ấy trên tổng điểm mọi nơi, nên cộng lại không quá 1.'],
      ['items[].reason', 'chữ', '', 'Lý do ngắn.'],
    ],
    notes: [
      'Trát luôn trả đủ ba nơi khi có từ ba ứng viên, kể cả nơi có điểm gần bằng 0. Ứng dụng nên ẩn những nơi điểm thấp.',
      'Nơi không ghi duties và chưa có trong history thì điểm cao nhất là 0,5.',
    ],
    request: { model: 'trat-route', messages: [{ role: 'user', content: '<du_lieu>…</du_lieu>' }] },
    data: {
      doc: { docType: 'Công văn', abstract: 'Về việc điều chỉnh mức lương tối thiểu từ năm 2027', issuingOrg: 'Bộ Nội vụ' },
      candidates: [
        {
          id: 'u01',
          name: 'Văn phòng',
          duties: 'Tổng hợp, tham mưu Ban Tổng giám đốc; quản lý văn thư, lưu trữ, con dấu; tổ chức hội nghị, lịch công tác; công tác thi đua khen thưởng, truyền thông, đối ngoại, phát ngôn; theo dõi việc thực hiện chỉ đạo của lãnh đạo.',
        },
        {
          id: 'u02',
          name: 'Phòng Tổ chức cán bộ',
          duties: 'Tổ chức bộ máy, quy hoạch, bổ nhiệm, tuyển dụng, đào tạo cán bộ; tiền lương, chế độ chính sách, bảo hiểm xã hội cho người lao động; quản lý hồ sơ nhân sự; công tác đảng, đoàn thể, bảo vệ chính trị nội bộ.',
        },
        {
          id: 'u03',
          name: 'Phòng Kế hoạch - Tài chính',
          duties: 'Xây dựng kế hoạch kinh doanh, ngân sách; quản lý tài chính, chi phí, thuế, hóa đơn; kế toán, báo cáo tài chính, quyết toán; quản lý vốn, thanh khoản, lãi suất huy động; dự trữ bắt buộc; báo cáo thống kê gửi cơ quan quản lý.',
        },
      ],
    },
    response: {
      items: [
        { id: 'u02', role: 'PRIMARY', reason: 'Chức năng nhiệm vụ khớp nội dung văn bản nhất trong 3 ứng viên', confidence: 1.0 },
        { id: 'u03', role: 'COORDINATE', reason: 'Chức năng nhiệm vụ khớp nội dung văn bản, xếp thứ 2 trong 3 ứng viên', confidence: 0.0 },
        { id: 'u01', role: 'COORDINATE', reason: 'Chức năng nhiệm vụ khớp nội dung văn bản, xếp thứ 3 trong 3 ứng viên', confidence: 0.0 },
      ],
    },
  },
  'trat-retention': {
    lead: 'Chọn trong bảng thời hạn gửi kèm một mục thời hạn lưu trữ cho văn bản.',
    takes: 'Một văn bản, bảng thời hạn',
    gives: 'Một mục trong bảng',
    send: [
      ['doc.abstract', 'chữ', 'cần', 'Trích yếu của văn bản.'],
      ['doc.docType, issuingOrg', 'chữ', '', 'Loại và cơ quan ban hành, dùng khi phải chọn mục chung.'],
      ['periods[].id, name', 'chữ', 'cần', 'Mã và tên từng mục trong bảng thời hạn.'],
      ['periods[].group', 'chữ', '', 'Nhóm của mục. Mục chung phải nằm trong nhóm có tên mở đầu bằng "Hồ sơ, tài liệu chung".'],
      ['periods[].years', 'chữ, số', '', 'Thời hạn. Trát không đọc trường này, ứng dụng tự tra theo id.'],
    ],
    get: [
      ['id', 'chữ hay null', '', 'Mã của mục được chọn, null khi không mục nào hợp.'],
      ['confidence', 'số', '', 'Độ chắc từ 0 tới 1. Bằng 0,5 là mục chung, nên để người dùng xem lại.'],
      ['reason', 'chữ', '', 'Vì sao chọn mục này.'],
    ],
    notes: ['Mục cần chọn phải nằm trong danh sách gửi lên. Ứng dụng cắt bớt bảng thì Trát chỉ chọn được trong phần còn lại.'],
    request: { model: 'trat-retention', messages: [{ role: 'user', content: '<du_lieu>…</du_lieu>' }] },
    data: {
      doc: {
        docType: 'Thông tư',
        field: null,
        abstract: 'Quy định về trình tự, thủ tục giám sát hoạt động phòng, chống rửa tiền trong lĩnh vực tiền tệ, hoạt động ngân hàng',
        issuingOrg: 'Ngân hàng Nhà nước Việt Nam',
      },
      periods: [
        {
          id: '1.1',
          group: 'Hồ sơ, tài liệu chung ngành Ngân hàng',
          name: 'Tập văn bản gửi chung đến cơ quan, đơn vị, tổ chức: Chủ trương, đường lối của Đảng và pháp luật của Nhà nước (hồ sơ nguyên tắc).',
          years: 'Đến khi văn bản hết hiệu lực thi hành',
        },
        {
          id: '258',
          group: 'Hồ sơ, tài liệu lĩnh vực phòng, chống rửa tiền',
          name: 'Quy trình, kỹ thuật bảo quản dữ liệu điện tử về phòng, chống rửa tiền.',
          years: '10 năm',
        },
      ],
    },
    response: { id: '258', reason: 'Nội dung văn bản khớp mục “Quy trình, kỹ thuật bảo quản dữ liệu điện tử về phòng, chống rửa tiền.”', confidence: 0.84 },
  },
  'trat-search': {
    lead: 'Đổi câu hỏi viết như nói, ví dụ "cv ngân hàng nhà nước gửi về tuần trước", thành bộ lọc để tìm văn bản.',
    takes: 'Câu hỏi',
    gives: 'Bộ lọc và từ khoá',
    send: [
      ['q', 'chữ', 'cần', 'Câu hỏi. Viết tắt như cv, bc hay viết không dấu đều đọc được.'],
      ['today', 'ngày', '', 'Ngày hôm nay, để tính "tháng trước", "quý 3". Không gửi thì lấy ngày của máy chủ.'],
      ['criteria[].key', 'chữ', 'cần', 'Tên tiêu chí ứng dụng lọc được. Tiêu chí không gửi thì không có trong kết quả.'],
      ['criteria[].type', 'chữ', 'cần', 'ORG là cơ quan, PERSON là người, DATE là ngày, TEXT là chữ, CATALOG là chọn trong danh mục.'],
      ['criteria[].values', 'danh sách', '', 'Danh mục của tiêu chí loại CATALOG.'],
    ],
    get: [
      ['kind', 'chữ hay null', '', 'incoming là văn bản đến, outgoing là văn bản đi, internal là nội bộ. Câu hỏi không nói thì null.'],
      ['filters[]', 'danh sách', '', 'Các cặp key, value. Ngày tách thành date_gte và date_lte.'],
      ['keywords', 'chữ hay null', '', 'Phần còn lại để tìm theo từ khoá.'],
      ['fullText', 'true, false', '', 'true khi câu hỏi muốn tìm trong nội dung văn bản.'],
    ],
    notes: [
      'Tên cơ quan và người ký giữ nguyên cách người hỏi viết, ứng dụng tự tra trong danh mục của mình.',
      'Hỏi hai cơ quan trong một câu thì có hai bộ lọc cùng key.',
    ],
    request: { model: 'trat-search', messages: [{ role: 'user', content: '<du_lieu>…</du_lieu>' }] },
    data: {
      q: 'cv ngân hàng nhà nước gửi về tuần trước',
      today: '2026-12-24',
      kinds: ['incoming', 'outgoing', 'internal'],
      criteria: [
        { key: 'org', type: 'ORG', label: 'Cơ quan ban hành (văn bản đến) hoặc nơi nhận (văn bản đi)' },
        { key: 'docType', type: 'CATALOG', label: 'Loại văn bản', values: ['Công văn', 'Quyết định', 'Thông báo', '… còn 13 mục'] },
        { key: 'date', type: 'DATE', label: 'Ngày văn bản (trả date_gte, date_lte)' },
      ],
    },
    response: {
      kind: 'incoming',
      filters: [
        { key: 'docType', value: 'Công văn' },
        { key: 'org', value: 'ngân hàng nhà nước' },
        { key: 'date_gte', value: '2026-12-14' },
        { key: 'date_lte', value: '2026-12-20' },
      ],
      keywords: null,
      fullText: false,
    },
  },
  'trat-draft': {
    lead: 'Viết dàn ý và phần thân cho văn bản đang soạn, dựa vào các ý người soạn đưa và một văn bản mẫu.',
    takes: 'Trích yếu, ý cần viết',
    gives: 'Dàn ý và phần thân',
    send: [
      ['abstract', 'chữ', 'cần', 'Trích yếu của văn bản sẽ soạn.'],
      ['purpose', 'chữ', '', 'Các ý cần viết. Bỏ trống thì Trát tự đề xuất nội dung và chờ lâu hơn.'],
      ['docType, orgName', 'chữ', '', 'Loại văn bản và cơ quan soạn.'],
      ['recipients', 'danh sách', '', 'Nơi nhận.'],
      ['length', 'chữ', '', 'SHORT, MEDIUM hay FULL.'],
      ['references[]', 'danh sách', '', 'Văn bản mẫu: symbolNumber, abstract, text. Trát chỉ đọc văn bản đầu tiên.'],
    ],
    get: [['outline', 'danh sách', '', 'Dàn ý, mỗi mục một câu.'], ['body', 'chữ', '', 'Phần thân, các đoạn cách nhau một dòng trống.']],
    notes: [
      'Thông tin Trát không có, như số văn bản hay ngày, để trong ngoặc vuông để người soạn điền.',
      'Đoạn nào Gemma viết lệch con số, ngày hay tên riêng thì Trát bỏ, dùng lại câu của người soạn.',
    ],
    request: { model: 'trat-draft', messages: [{ role: 'user', content: '<du_lieu>…</du_lieu>' }] },
    data: {
      docType: 'Công văn',
      abstract: 'V/v rà soát bãi trông giữ xe dưới gầm cầu',
      purpose: 'Sở Xây dựng rà soát các bãi trông giữ xe dưới gầm cầu trước ngày 20/01/2027; Công an tỉnh kiểm tra việc phòng cháy, chữa cháy',
      length: 'SHORT',
      orgName: 'Ủy ban nhân dân tỉnh Hòa An',
      recipients: ['Sở Xây dựng', 'Công an tỉnh'],
    },
    response: {
      outline: [
        'Mở đầu: Về việc rà soát bãi trông giữ xe dưới gầm cầu, Ủy ban nhân dân tỉnh Hòa An có ý kiến như sau',
        'Sở Xây dựng rà soát các bãi trông giữ xe dưới gầm cầu trước ngày 20/01/2027',
        'Công an tỉnh kiểm tra việc phòng cháy, chữa cháy',
      ],
      body: 'Về việc rà soát bãi trông giữ xe dưới gầm cầu, Ủy ban nhân dân tỉnh Hòa An có ý kiến như sau:\n\nSở Xây dựng rà soát các bãi trông giữ xe dưới gầm cầu trước ngày 20/01/2027.\n\nCông an tỉnh kiểm tra việc phòng cháy, chữa cháy.',
    },
  },
  'trat-chat': {
    lead: 'Trả lời câu hỏi của người dùng, và gọi công cụ do ứng dụng mô tả khi cần dữ liệu.',
    takes: 'Cuộc trò chuyện, công cụ',
    gives: 'Câu trả lời hay lời gọi công cụ',
    flow: [
      'Ứng dụng gửi câu hỏi kèm mô tả công cụ.',
      'Trát cần dữ liệu thì trả tool_calls, chưa trả lời.',
      'Ứng dụng tự chạy công cụ, thêm kết quả vào messages với role là tool, rồi gọi lại.',
      'Trát đọc dữ liệu và trả lời, finish_reason là stop.',
    ],
    send: [
      ['messages', 'danh sách', 'cần', 'Cuộc trò chuyện theo chuẩn OpenAI. Luật trả lời đặt ở tin nhắn system, Trát tự ghép vào câu hỏi đầu tiên.'],
      ['tools', 'danh sách', '', 'Công cụ Trát được gọi: tên, dùng khi nào, tham số.'],
      ['stream', 'true, false', '', 'true thì câu trả lời về dần từng mẩu.'],
    ],
    get: [
      ['message.content', 'chữ', '', 'Câu trả lời. Rỗng khi Trát đang gọi công cụ.'],
      [
        'message.tool_calls[]',
        'danh sách',
        '',
        'Công cụ Trát muốn gọi: function.name và function.arguments. arguments là chuỗi JSON, phải parse thêm.',
      ],
      ['finish_reason', 'chữ', '', 'tool_calls khi còn chờ dữ liệu, stop khi đã trả lời xong.'],
    ],
    notes: [
      'Trát không tự chạy công cụ nào. Ứng dụng quyết định có chạy hay không, và chạy bằng quyền của người đang hỏi.',
      'Luật trả lời càng dài thì Trát chọn công cụ càng kém, nên chỉ giữ những luật cần thiết.',
    ],
    request: null,
    data: null,
    response: null,
    turns: [
      [
        'Request 1',
        'câu hỏi và công cụ',
        {
          model: 'trat-chat',
          messages: [
            { role: 'system', content: 'Bạn là trợ lý tra cứu văn bản…' },
            { role: 'user', content: 'Có công điện nào về vụ cháy bãi giữ xe không, hạn báo cáo là khi nào?' },
          ],
          tools: ['… 3 công cụ'],
        },
      ],
      [
        'Response 1',
        '3,9 giây',
        {
          choices: [
            {
              message: {
                content: '',
                tool_calls: [{ id: 'F2KpW…', type: 'function', function: { name: 'search_documents', arguments: '{"query":"cháy bãi giữ xe"}' } }],
              },
              finish_reason: 'tool_calls',
            },
          ],
        },
      ],
      [
        'Request 2',
        'thêm hai tin nhắn',
        {
          messages: [
            '… hai tin nhắn đầu',
            { role: 'assistant', tool_calls: ['… như trên'] },
            { role: 'tool', tool_call_id: 'F2KpW…', content: '{"total": 1, "documents": […]}' },
          ],
        },
      ],
      [
        'Response 2',
        '8,9 giây',
        {
          choices: [
            {
              message: { content: 'Có một công điện về vụ cháy bãi trông giữ xe dưới gầm cầu Vĩnh Tuy, Hà Nội. Hạn báo cáo: Bộ Xây dựng: Ngày…' },
              finish_reason: 'stop',
            },
          ],
        },
      ],
    ],
  },
}

export type BaseModel = { name: string; by: string; license: string; url: string; models: ModelId[]; use: string }

// Model gốc Trát dựng lên. Không có trat-search vì model này dùng luật
export const BASES: BaseModel[] = [
  { name: 'PP-OCRv6_small_det', by: 'PaddleOCR', license: 'Apache-2.0', models: ['trat-ocr'], use: 'Dùng nguyên bản để tìm dòng chữ', url: 'https://github.com/PaddlePaddle/PaddleOCR' },
  { name: 'VietOCR vgg_seq2seq', by: 'pbcquoc', license: 'Apache-2.0', models: ['trat-ocr'], use: 'Train thêm trên chữ văn bản hành chính', url: 'https://github.com/pbcquoc/vietocr' },
  { name: 'BamiBERT', by: 'Qualcomm AI Research', license: 'BSD 3-Clause Clear, Qualcomm RAIL', models: ['trat-extract', 'trat-classify'], use: 'Train hai bản: trích thông tin, phân loại', url: 'https://huggingface.co/Qualcomm-AI-Research/BamiBERT' },
  { name: 'multilingual-e5-small', by: 'intfloat', license: 'MIT', models: ['trat-classify', 'trat-form'], use: 'Train so lĩnh vực và gắn nhãn tờ khai', url: 'https://huggingface.co/intfloat/multilingual-e5-small' },
  { name: 'multilingual-e5-base', by: 'intfloat', license: 'MIT', models: ['trat-route'], use: 'Train so văn bản với chức năng phòng ban', url: 'https://huggingface.co/intfloat/multilingual-e5-base' },
  { name: 'bge-reranker-v2-m3', by: 'BAAI', license: 'Apache-2.0', models: ['trat-related', 'trat-retention'], use: 'Train trên cặp văn bản gắn nhãn tay', url: 'https://huggingface.co/BAAI/bge-reranker-v2-m3' },
  { name: 'ConvNeXt-Tiny', by: 'torchvision', license: 'BSD-3-Clause', models: ['trat-sign-layout'], use: 'Train tìm vùng ký, thêm phần đầu DETR', url: 'https://download.pytorch.org/models/convnext_tiny-983f1562.pth' },
  { name: 'Gemma 4 E2B', by: 'Google DeepMind', license: 'Apache-2.0', models: ['trat-summary', 'trat-draft', 'trat-form', 'trat-chat'], use: 'Dùng nguyên bản; trò chuyện có phần train thêm', url: 'https://huggingface.co/unsloth/gemma-4-E2B-it-GGUF' },
]

export const ERRORS: [string, string, string][] = [
  ['400', 'Request sai chỗ nào đó', 'error.message nói rõ sai gì: tên model, JSON hỏng ở ký tự thứ mấy, ảnh nào không mở được.'],
  ['401', 'Thiếu key, sai key hay key đã thu hồi', 'Kiểm tra header Authorization: Bearer <key>.'],
  ['403', 'Key không được phép', 'Key không được gọi model này, đang tạm khoá, đã hết hạn, hay gọi từ địa chỉ không cho phép. Nhờ người quản trị xem ở trang API key.'],
  ['429', 'Key đã dùng hết lượt trong ngày', 'Chờ tới 0 giờ, hay nhờ người quản trị tăng giới hạn.'],
  ['500', 'Trát gặp lỗi', 'Gọi lại một lần. Vẫn lỗi thì báo người quản trị kèm giờ gọi.'],
  ['502', 'Gemma không trả lời', 'Gọi lại sau vài giây. Chỉ gặp ở trat-form, trat-draft, trat-chat.'],
  ['503', 'Model đang tạm dừng', 'Người quản trị đang tạm dừng model này ở trang Model.'],
]
