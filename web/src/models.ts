// Các model trat-*, nhóm theo việc như bảng chọn model trong Figma (component "Model picker")
import type { ModelId } from './api'

/**
 * `upload` là model nhận tệp người dùng tải lên, nên trang Chạy thử hiện được. trat-related, trat-search, trat-route,
 * trat-summary, trat-draft, trat-retention, trat-form và trat-chat thì không: chúng nhận danh sách ứng viên, câu hỏi tra cứu, chữ
 * của văn bản, bảng thời hạn lưu trữ, khuôn JSON hay danh sách công cụ của client, mà
 * trang Chạy thử không có chỗ nhập những thứ ấy.
 */
export const MODELS: { id: ModelId; group: string; title: string; upload: boolean }[] = [
  { id: 'trat-ocr', group: 'Đọc chữ', title: 'Đọc chữ trang quét', upload: true },
  { id: 'trat-extract', group: 'Trích thông tin', title: 'Trích thông tin văn bản đến', upload: true },
  { id: 'trat-classify', group: 'Phân loại', title: 'Gợi ý phân loại văn bản đi', upload: true },
  { id: 'trat-sign-layout', group: 'Vị trí ký, đóng dấu', title: 'Gợi ý vị trí ký, đóng dấu', upload: true },
  { id: 'trat-related', group: 'Văn bản liên quan', title: 'Gợi ý văn bản liên quan', upload: false },
  { id: 'trat-search', group: 'Tra cứu', title: 'Hiểu câu hỏi tra cứu', upload: false },
  { id: 'trat-route', group: 'Xử lý văn bản đến', title: 'Gợi ý nơi xử lý', upload: false },
  { id: 'trat-summary', group: 'Tóm tắt', title: 'Tóm tắt văn bản, tách việc cần làm', upload: false },
  { id: 'trat-draft', group: 'Soạn thảo', title: 'Gợi ý nội dung văn bản đi', upload: false },
  { id: 'trat-retention', group: 'Lưu trữ', title: 'Gợi ý thời hạn lưu trữ', upload: false },
  { id: 'trat-form', group: 'Điền biểu mẫu', title: 'Điền trường biểu mẫu theo khuôn client gửi', upload: false },
  { id: 'trat-chat', group: 'Trả lời câu hỏi', title: 'Trả lời câu hỏi, gọi công cụ của client', upload: false },
]

/** Model trang Chạy thử hiện được: chỉ những model nhận tệp tải lên. */
export const UPLOAD_MODELS = MODELS.filter((m) => m.upload)

export const modelTitle = (id: string) => MODELS.find((m) => m.id === id)?.title ?? id
