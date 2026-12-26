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

// can_run: bản này cho chạy lại được từ trang Model; không được thì why nói vì sao (server/releases.py)
export type ModelInfo = {
  id: ModelId
  title: string
  pipeline: string[]
  active: string | null
  versions: (Release & { can_run: boolean; why: string | null })[]
  // lúc bắt đầu tạm dừng (giây unix), null là đang nhận gọi
  paused: number | null
}

// ---- trang Chạy thử (server/api_try.py)

// poly: bốn góc theo phần trăm trang, chỉ có ở dòng chữ nằm chéo hay nằm dọc, để tô theo đúng hướng dòng
export type Region = {
  key: string; label: string; page: number; box: [number, number, number, number]; score: number | null
  poly?: [number, number][]
}
export type Step = { name: string; seconds: number }
export type Suggested = { value: string; confidence: number; reason: string } | null

// kết quả của một lần chạy: output là JSON hệ thống sẽ nhận, request là thân request, data là phần giữa hai thẻ <du_lieu>
export type TrialResult = {
  model: ModelId
  steps: Step[]
  output: Record<string, unknown>
  request: Record<string, unknown>
  data: Record<string, unknown> | null
  source: 'text' | 'ocr' | 'scan' | 'data'
  regions?: Region[]
  page?: number
  // trat-ocr: từng trang đã đọc, trang đếm từ 0
  pages?: { page: number; text: string; seconds: number; lines: { text: string; score: number; box: Box }[] }[]
  // trat-sign-layout: trang đã gửi, chữ của từng dòng theo id, chỗ ghi số và ngày
  sent?: number[]
  line_text?: Record<string, string>
  fill?: FillInfo
  template?: Template
  // trat-classify: kết quả khi chỉ có trích yếu, để so với khi có dự thảo
  alone?: Record<string, Suggested>
  // trat-draft: bản viết khi bỏ trống ý cần viết
  blank?: { outline: string[]; body: string }
  // trat-search: mỗi câu hỏi một kết quả, parts là cụm từ nào thành bộ lọc nào
  items?: SearchItem[]
  // trat-chat
  message?: ChatMessage
  finish?: string
}
export type SearchItem = {
  q: string; ms: number; parts: { key: string; start: number; end: number }[]
  output: { kind: string | null; filters: { key: string; value: string }[]; keywords: string | null; fullText: boolean }
}

export type TrialHead = {
  id: string; model: ModelId; file_id: string | null; input_id: string | null; version: string | null; created: number; ms: number | null
  status: 'running' | 'ok' | 'stopped' | 'error'; error: string | null
}
export type Mark = { verdict: 'ok' | 'wrong'; value: string | null }
export type Trial = TrialHead & {
  result: TrialResult | null
  marks: Record<string, Mark>
  progress?: { steps: Step[]; seconds: number; stopping: boolean; now: { name: string; seconds: number } | null }
}
export type LastTrials = Record<string, { created: number; version: string | null; ms: number }>

export type InputHead = { id: string; name: string; created: number; updated: number }
export type Input<T = Record<string, unknown>> = InputHead & { model: ModelId; data: T }

export type Template = { id: string; name: string; groups: { title: string; key: string | null; fields: TemplateField[] }[] }
export type TemplateField = { name: string; key: string; type: 'text' | 'date' | 'number'; note?: string }
export type Catalogs = { docTypes: string[]; fields: string[] }
export type Criterion = { key: string; type: string; label: string; name: string; values?: string[]; off?: boolean }
export type Unit = { id: string; type: string; name: string; duties: string }
export type Period = { id: string; group: string; name: string; years: string; note?: string }
export type Tool = { name: string; description: string; parameters: { type: string; properties: Record<string, { type: string; description?: string }>; required?: string[] }; on: boolean; answer: unknown }
export type ChatSetup = { system: string; tools: Tool[]; questions: [string, string][] }
export type ToolCall = { id: string; type: string; function: { name: string; arguments: string } }
export type ChatMessage = { role: 'system' | 'user' | 'assistant' | 'tool'; content: string | null; tool_calls?: ToolCall[]; tool_call_id?: string; ms?: number; trial?: string; verdict?: 'ok' | 'wrong' }
export type Shared = { templates: Template[]; catalogs: Catalogs; criteria: Criterion[]; units: Unit[]; periods: Period[]; chat: ChatSetup }
export type Sample = { file: string; title: string; note: string }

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

// ---- trang Model, trang API key (server/api_admin.py)

export type PeriodId = 'today' | '7d' | '30d'
export type Summary = { calls: number; errors: number; rejected: number; mean_ms: number | null; p95_ms: number | null; max_ms: number | null; last: number | null }
export type Stats = Summary & {
  period: PeriodId
  buckets: { ts: number; calls: number; bad: number }[]
  models: Partial<Record<ModelId, Summary>>
  keys: Record<string, Summary>
  slowest: { id: number; ts: number; key_id: string; model: ModelId; ms: number }[]
  ips: number
  // tên của mọi key từng gọi, kể cả key đã thu hồi
  names: Record<string, string>
}
export type CallRow = { id: number; ts: number; key_id: string; model: ModelId | ''; ms: number; status: number; version: string | null; ip: string | null; note: string | null }
export type CallPage = { total: number; page: number; size: number; rows: CallRow[]; names: Record<string, string> }
export type CallDetail = CallRow & { key: string; request: string | null; response: string | null; keeps_content: boolean }
export type CallFilter = { period: PeriodId; model?: string; key?: string; status?: string; slower?: number; ip?: string; page?: number }

export type ApiKey = {
  id: string; name: string; prefix: string; created: number; used_today: number; last_used: number | null
  // null là không giới hạn
  models: ModelId[] | null; daily_limit: number | null; expires: number | null; ips: string[] | null
  keep_content: boolean; paused: number | null; old_until: number | null
}
export type KeyChange = Partial<{ name: string; models: ModelId[] | null; daily_limit: number | null; expires: number | null; ips: string[] | null; keep_content: boolean; paused: boolean }>
export type KeyList = { keys: ApiKey[]; server: { id: 'env'; name: string; prefix: string; enabled: boolean; used_today: number; last_used: number | null } }

// máy chủ trả 401 khi phiên đăng nhập hết hạn hay bị xoá; AuthGate nghe sự kiện này để quay về trang đăng nhập
export const UNAUTHORIZED = 'trat:unauthorized'

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (response.status === 401 && !url.startsWith('/api/auth/')) window.dispatchEvent(new Event(UNAUTHORIZED))
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(typeof body.detail === 'string' ? body.detail : `máy chủ trả lỗi ${response.status}`)
  }
  return response.json()
}

const remove: RequestInit = { method: 'DELETE' }

// tham số trên đường dẫn, bỏ mục trống
function query(values: Record<string, string | number | undefined>) {
  const out = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) if (value !== undefined && value !== '') out.set(key, String(value))
  return out.toString()
}

const json = (body: unknown, method = 'POST'): RequestInit => ({
  method,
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
  deleteFile: (id: string) => request(`/api/files/${id}`, remove),
  renameFile: (id: string, name: string) => request<FileItem>(`/api/files/${id}`, json({ name }, 'PATCH')),
  samples: () => request<Sample[]>('/api/samples'),
  useSample: (file: string) => request<FileItem>(`/api/samples/${encodeURIComponent(file)}`, { method: 'POST' }),
  shared: <K extends keyof Shared>(name: K) => request<{ value: Shared[K]; changed: boolean }>(`/api/shared/${name}`),
  saveShared: <K extends keyof Shared>(name: K, value: Shared[K] | null) => request<{ value: Shared[K]; changed: boolean }>(`/api/shared/${name}`, json({ value }, 'PUT')),
  examples: <T>(model: ModelId) => request<T[]>(`/api/examples/${model}`),
  inputs: (model: ModelId) => request<InputHead[]>(`/api/inputs?model=${model}`),
  input: <T>(id: string) => request<Input<T>>(`/api/inputs/${id}`),
  addInput: <T>(model: ModelId, name: string, data: T) => request<Input<T>>('/api/inputs', json({ model, name, data })),
  changeInput: <T>(id: string, change: { name?: string; data?: T }) => request<Input<T>>(`/api/inputs/${id}`, json(change, 'PATCH')),
  deleteInput: (id: string) => request(`/api/inputs/${id}`, remove),
  startTrial: (body: { model: ModelId; file_id?: string; input_id?: string; page?: number; options?: Record<string, unknown> }) => request<Trial>('/api/trials', json(body)),
  trial: (id: string) => request<Trial>(`/api/trials/${id}`),
  trials: (model: ModelId, item: { file_id?: string; input_id?: string }) => request<TrialHead[]>(`/api/trials?${query({ model, ...item })}`),
  lastTrials: (model: ModelId) => request<LastTrials>(`/api/trials/last?model=${model}`),
  stopTrial: (id: string) => request(`/api/trials/${id}/stop`, { method: 'POST' }),
  deleteTrial: (id: string) => request(`/api/trials/${id}`, remove),
  mark: (id: string, key: string, mark: Mark | null) => request<Record<string, Mark>>(`/api/trials/${id}/marks/${encodeURIComponent(key)}`, json(mark ?? { verdict: null }, 'PUT')),
  fillCheck: (trialId: string, values: FillValues) => request<FillInfo>('/api/fill/check', json({ trial_id: trialId, ...values })),
  fillWrite: (trialId: string, values: FillValues) =>
    request<{ url: string; signed: boolean; fill: FillInfo }>('/api/fill', json({ trial_id: trialId, ...values })),
  fillUndo: (fileId: string) => request(`/api/fill/${fileId}`, remove),
  models: () => request<ModelInfo[]>('/api/models'),
  switchVersion: (model: ModelId, version: string) => request<ModelInfo>(`/api/models/${model}/active`, json({ version })),
  pauseModel: (model: ModelId, paused: boolean) => request<ModelInfo>(`/api/models/${model}/pause`, json({ paused })),
  stats: (period: PeriodId, only: { model?: string; key?: string } = {}) => request<Stats>(`/api/stats?${query({ period, ...only })}`),
  calls: (filter: CallFilter) => request<CallPage>(`/api/calls?${query(filter)}`),
  call: (id: number) => request<CallDetail>(`/api/calls/${id}`),
  keys: () => request<KeyList>('/api/keys'),
  createKey: (body: KeyChange) => request<ApiKey & { key: string }>('/api/keys', json(body)),
  changeKey: (id: string, change: KeyChange) => request<ApiKey>(`/api/keys/${id}`, json(change, 'PATCH')),
  rotateKey: (id: string) => request<ApiKey & { key: string }>(`/api/keys/${id}/rotate`, { method: 'POST' }),
  revokeKey: (id: string) => request(`/api/keys/${id}`, remove),
}

export const callsCsv = (filter: CallFilter) => `/api/calls.csv?${query({ ...filter, page: undefined })}`
export const originalUrl = (file: FileItem) => `/api/files/${file.id}/original`
export const sampleUrl = (sample: Sample) => `/api/samples/${encodeURIComponent(sample.file)}/picture.png`

// unsigned: bỏ ô chữ ký số, ô số, ô ngày đã ký, như bản chưa ký hệ thống gửi cho trat-sign-layout
export const pageUrl = (file: FileItem, page: number, unsigned = false) => `/api/files/${file.id}/pages/${page}.png${unsigned ? '?forms=0' : ''}`

// bản đã ghi số, ngày, tải về với tên <tên gốc>-filled
export const filledUrl = (file: FileItem) => `/api/files/${file.id}/filled`
