// Mười hai model trat-*, nhóm theo việc người dùng cần làm. Bảng chọn model, trang Model, mục lục Docs đều đọc từ đây (Figma: v8_base.py, GROUPS).
import type { ModelId } from './api'

export type ModelMeta = { id: ModelId; title: string; kind: 'file' | 'data' }

// file: chạy trên tệp đã tải lên, các model này dùng chung một kho tệp. data: nhận dữ liệu người thử nhập, mỗi model một danh sách riêng
export const GROUPS: { name: string; models: ModelMeta[] }[] = [
  { name: 'Đọc văn bản', models: [
    { id: 'trat-ocr', title: 'Đọc chữ trang quét', kind: 'file' },
    { id: 'trat-extract', title: 'Trích thông tin văn bản', kind: 'file' },
    { id: 'trat-classify', title: 'Phân loại văn bản', kind: 'data' },
    { id: 'trat-summary', title: 'Tóm tắt văn bản', kind: 'file' },
    { id: 'trat-sign-layout', title: 'Tìm chỗ ký, đóng dấu', kind: 'file' },
    { id: 'trat-form', title: 'Điền biểu mẫu', kind: 'file' },
  ] },
  { name: 'Chọn giúp', models: [
    { id: 'trat-related', title: 'Tìm văn bản liên quan', kind: 'data' },
    { id: 'trat-route', title: 'Gợi ý nơi xử lý', kind: 'data' },
    { id: 'trat-retention', title: 'Chọn thời hạn lưu trữ', kind: 'data' },
  ] },
  { name: 'Hỏi và soạn', models: [
    { id: 'trat-search', title: 'Hiểu câu hỏi tra cứu', kind: 'data' },
    { id: 'trat-draft', title: 'Soạn văn bản', kind: 'data' },
    { id: 'trat-chat', title: 'Trò chuyện, gọi công cụ', kind: 'data' },
  ] },
]
export const MODELS = GROUPS.flatMap((group) => group.models)
export const modelMeta = (id: string | undefined) => MODELS.find((m) => m.id === id)
export const modelTitle = (id: string) => modelMeta(id)?.title ?? (id || 'không rõ')
