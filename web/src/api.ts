// Kiểu dữ liệu và hàm gọi API của backend FastAPI (server/main.py)

export type FileItem = {
  id: string
  name: string
  kind: 'pdf' | 'image'
  pages: number
  size: number
  has_text: number
  created: number
}

export type ModelId = 'trat-ocr' | 'trat-extract' | 'trat-classify' | 'trat-sign-layout' | 'trat-related' | 'trat-search' | 'trat-route' | 'trat-summary' | 'trat-draft' | 'trat-retention' | 'trat-form' | 'trat-chat'

// điểm của một phiên bản trên từng loại chữ đầu vào: trường -> [số đúng, tổng], theo scripts/bench_doc.py
export type Bench = Record<string, Record<string, [number, number]>>

// điểm theo dòng cho model không chấm bằng bench_doc (trat-ocr, trat-classify): value là tỉ lệ 0-1, cao là tốt (issue #20)
export type Score = { name: string; value: number; detail: string }

export type Release = {
  version: string
  date: string
  notes: string
  paths?: Record<string, string>
  bench?: Bench
  scores?: Score[]
}

// một lần gọi thật: [giờ (giây unix), thời gian (ms), mã trạng thái]
export type Call = [number, number, number]

// trang Model (issue #39): số liệu 30 ngày tính từ bảng api_calls
export type ModelInfo = {
  id: ModelId
  title: string
  pipeline: string[]
  active: string | null
  versions: Release[]
  mean_ms: number | null
  calls: number
  errors: number
  // 30 lần gọi gần nhất, cho đường thời gian trên thẻ
  recent: Call[]
}
export type ModelDetail = ModelInfo & { history: Call[] }

// poly: bốn góc theo phần trăm trang, chỉ có ở dòng chữ nằm chéo hay nằm dọc, để tô theo đúng hướng dòng
export type Region = {
  key: string; label: string; page: number; box: [number, number, number, number]; score: number | null
  poly?: [number, number][]
}

export type TryBox = { box: [number, number, number, number]; label: string; score?: number }

export type TryResult = {
  model: ModelId
  page: number
  source: 'text' | 'ocr' | 'scan'
  steps: { name: string; seconds: number }[]
  output: Record<string, unknown>
  request: Record<string, unknown>
  input?: string
  image: { width: number; height: number; url: string }
  boxes: TryBox[]
  // vùng tô lên trang (issue #38): key trùng với dòng kết quả, box theo phần trăm trang, page đếm từ 0
  regions: Region[]
  // trat-sign-layout: chữ của từng dòng theo id, để hiện dòng model chọn
  line_text?: Record<string, string>
  // trat-sign-layout: các trang (đếm từ 0) đã gửi kèm request
  pages?: number[]
  // trat-sign-layout: chỗ ghi số, ngày trên trang đầu (issue #52)
  fill?: FillInfo
}

// ---- ghi số, ngày (issue #52, server/main.py /api/fill)
export type Box = [number, number, number, number]
// chỗ trống trên dòng số, dòng ngày; NUMBER_LINE, DATE_LINE là cả dòng khi văn bản không có dòng đó
export type SlotKey = 'NUMBER' | 'SYMBOL' | 'PLACE' | 'DAY' | 'MONTH' | 'YEAR' | 'NUMBER_LINE' | 'DATE_LINE'
export type FillHint = { level: 'warn'; text: string }
export type FillFont = { family: string; size: number; italic: boolean; bold: boolean; color: string; source: 'pdf' | 'default' }
export type FillSlot = {
  box: Box // khung phủ chỗ trống, phần trăm trang
  baseline: number // đường chân chữ của hàng, phần trăm chiều cao trang
  current: string // chữ đang có ở chỗ đó
  filled: boolean // đã có số, ngày; chỉ ghi khi người dùng bấm Đổi
  align: 'left' | 'right' | 'center'
  prefix: string // chữ in sẵn ngay trước chỗ trống: "BC-" của ký hiệu, "20" của năm
  grow: boolean // chữ được tràn ra phần giấy trắng ngoài ô thay vì thu nhỏ
  text: string | null // chữ sẽ ghi, đã thêm số 0
}
export type FillItem = {
  // model: ô model tìm; text: dòng tìm được trong chữ của trang; default: không có dòng, đặt cả dòng theo Nghị định 30
  source: 'model' | 'text' | 'default'
  confidence: number | null
  line: boolean
  row: string | null
  font: FillFont
  slots: Partial<Record<SlotKey, FillSlot>>
  hints: FillHint[]
  symbol?: string
  place?: string
}
export type FillInfo = { number: FillItem; date: FillItem; errors: string[] }
export type FillValues = {
  issueNumber?: string
  symbol?: string
  place?: string
  day?: number
  month?: number
  year?: number
  boxes: Partial<Record<SlotKey, Box>>
  edit: SlotKey[]
}

// days: số lần gọi mỗi ngày trong 30 ngày (ngày cuối là hôm nay), errors_days: số lần lỗi mỗi ngày (issue #40)
export type ApiKey = { id: string; name: string; prefix: string; created: number; calls: number; last_used: number | null; days: number[]; errors_days: number[] }
export type KeyList = { keys: ApiKey[]; server: { enabled: boolean; calls: number; last_used: number | null; days: number[]; errors_days: number[] } }
export type RecentCall = { ts: number; key: string; model: string; ms: number; status: number }

// máy chủ trả 401 khi phiên đăng nhập hết hạn hay bị xoá; AuthGate nghe sự kiện này để quay về trang đăng nhập
export const UNAUTHORIZED = 'trat:unauthorized'

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (response.status === 401 && !url.startsWith('/api/auth/')) window.dispatchEvent(new Event(UNAUTHORIZED))
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(body.detail ?? `${response.status} ${response.statusText}`)
  }
  return response.json()
}

const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify(body),
})

export type Me = { user: string | null; required: boolean }

export const api = {
  me: () => request<Me>('/api/auth/me'),
  login: (username: string, password: string) => request<{ user: string }>('/api/auth/login', json({ username, password })),
  logout: () => request<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),
  files: () => request<FileItem[]>('/api/files'),
  upload: (files: File[]) => {
    const form = new FormData()
    files.forEach((file) => form.append('files', file))
    return request<FileItem[]>('/api/files', { method: 'POST', body: form })
  },
  deleteFile: (id: string) => request(`/api/files/${id}`, { method: 'DELETE' }),
  tryModel: (fileId: string, model: ModelId, page: number) => request<TryResult>('/api/try', json({ file_id: fileId, model, page })),
  fillCheck: (fileId: string, values: FillValues) => request<FillInfo>('/api/fill/check', json({ file_id: fileId, ...values })),
  fillWrite: (fileId: string, values: FillValues) =>
    request<{ url: string; signed: boolean; fill: FillInfo }>('/api/fill', json({ file_id: fileId, ...values })),
  fillUndo: (fileId: string) => request(`/api/fill/${fileId}`, { method: 'DELETE' }),
  models: () => request<ModelInfo[]>('/api/models'),
  model: (model: ModelId) => request<ModelDetail>(`/api/models/${model}`),
  recentCalls: () => request<RecentCall[]>('/api/calls/recent'),
  keys: () => request<KeyList>('/api/keys'),
  createKey: (name: string) => request<ApiKey & { key: string }>('/api/keys', json({ name })),
  revokeKey: (id: string) => request(`/api/keys/${id}`, { method: 'DELETE' }),
}

// unsigned: bỏ ô chữ ký số, ô số, ô ngày đã ký, như bản chưa ký hệ thống gửi cho trat-sign-layout
export const pageUrl = (file: FileItem, page: number, unsigned = false) => `/api/files/${file.id}/pages/${page}.png${unsigned ? '?forms=0' : ''}`

// bản đã ghi số, ngày, tải về với tên <tên gốc>-filled
export const filledUrl = (file: FileItem) => `/api/files/${file.id}/filled`
