// Dữ liệu đã tải của từng trang, giữ trong bộ nhớ của tab (issue #44). Mở lại một trang thì useLoad lấy bản ở đây vẽ
// ngay ở khung hình đầu rồi mới hỏi lại máy chủ, nên trang không nháy khung xám chờ mỗi lần đổi trang. Tải lại trình duyệt
// thì mất, không lưu xuống ổ.
import { api } from './api'

const store = new Map<string, unknown>()

export function peek<T>(key: string): T | undefined {
  return store.get(key) as T | undefined
}

export function keep<T>(key: string, value: T): T {
  store.set(key, value)
  return value
}

export function forget(key: string) {
  store.delete(key)
}

// tên khoá và hàm tải của từng loại dữ liệu, dùng chung cho useLoad và prefetch để hai bên không lệch nhau
export const loaders = {
  models: () => api.models(),
  keys: () => api.keys(),
  files: () => api.files(),
}

// tải sẵn dữ liệu các trang sau khi vào app, để lần đầu bấm sang trang nào cũng có sẵn; lỗi thì bỏ qua, trang tự tải lại khi mở
export function prefetch() {
  const jobs: [string, () => Promise<unknown>][] = [
    ['models', loaders.models],
    ['keys', loaders.keys],
    ['files', loaders.files],
    ['stats:today::', () => api.stats('today')],
  ]
  for (const [key, load] of jobs) {
    if (!store.has(key)) load().then((value) => keep(key, value), () => undefined)
  }
}
