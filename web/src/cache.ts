// Dữ liệu đã tải của từng trang, giữ trong bộ nhớ của tab (issue #44). Mở lại một trang thì useLoad lấy bản ở đây vẽ
// ngay ở khung hình đầu rồi mới hỏi lại máy chủ, nên trang không nháy khung xám chờ mỗi lần đổi trang. Tải lại trình duyệt
// thì mất, không lưu xuống ổ.
import { api, type ModelId } from './api'
import { MODELS } from './models'

const store = new Map<string, unknown>()

export function peek<T>(key: string): T | undefined {
  return store.get(key) as T | undefined
}

export function keep<T>(key: string, value: T): T {
  store.set(key, value)
  return value
}

// tên khoá và hàm tải của từng loại dữ liệu, dùng chung cho useLoad và prefetch để hai bên không lệch nhau
export const loaders = {
  models: () => api.models(),
  model: (id: ModelId) => api.model(id),
  keys: () => api.keys(),
  recentCalls: () => api.recentCalls(),
  files: () => api.files(),
}

// tải sẵn dữ liệu của mọi trang sau khi vào app, để lần đầu bấm sang trang nào cũng có sẵn; lỗi thì bỏ qua, trang tự tải
// lại khi mở
export function prefetch() {
  const jobs: [string, () => Promise<unknown>][] = [
    ['models', loaders.models],
    ['keys', loaders.keys],
    ['recentCalls', loaders.recentCalls],
    ['files', loaders.files],
    ...MODELS.map((m): [string, () => Promise<unknown>] => [`model:${m.id}`, () => loaders.model(m.id)]),
  ]
  for (const [key, load] of jobs) {
    if (!store.has(key)) load().then((value) => keep(key, value), () => undefined)
  }
}
