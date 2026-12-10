// Bốn model trat-*, nhóm theo việc như bảng chọn model trong Figma (component "Model picker")
import type { ModelId } from './api'

export const MODELS: { id: ModelId; group: string; title: string }[] = [
  { id: 'trat-ocr', group: 'Đọc chữ', title: 'Đọc chữ trang quét' },
  { id: 'trat-extract', group: 'Trích thông tin', title: 'Trích thông tin văn bản đến' },
  { id: 'trat-classify', group: 'Phân loại', title: 'Gợi ý phân loại văn bản đi' },
  { id: 'trat-sign-layout', group: 'Vị trí ký, đóng dấu', title: 'Gợi ý vị trí ký, đóng dấu' },
]

export const modelTitle = (id: string) => MODELS.find((m) => m.id === id)?.title ?? id
