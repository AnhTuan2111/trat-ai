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

export type Task = { id: string; name: string; code: string; description: string }

export type Recognizer = {
  id: string
  name: string
  path: string
  source: string
  size_mb: number
  updated: number
  scores: Record<string, string>
  default: boolean
  // các bộ label model đã thấy lúc train; null là không rõ (model train trước khi có tệp ghi)
  trained_on: { train: string[]; val: string[]; keys: string[] } | null
}

export type PaddleModel = { name: string; role: string; size_mb: number; updated: number }

export type ResultItem = {
  kind: 'line' | 'number' | 'date' | 'point' | 'seal'
  text?: string
  label?: string
  score?: number
  box?: [number, number, number, number]
  point?: [number, number]
  filled?: boolean
}

export type Run = {
  id: string
  file_id: string
  file_name: string
  page: number
  task: string
  model: string
  seconds: number
  summary: string
  created: number
  route?: 'text' | 'ocr'
  image?: { width: number; height: number; url: string }
  items?: ResultItem[]
}

// dòng vừa xoá khỏi một bộ label, giữ lại để nút Hoàn tác chèn về chỗ cũ
export type RemovedLine = { index: number; image: string; text: string }

export type SetRole = 'train' | 'val' | 'test' | 'draft' | 'other'
export type LabelSet = { id: string; name: string; group: string; role: SetRole; root: string; count: number; updated: number }
export type LabelLine = { index: number; image: string; text: string }

export type JobStatus = 'queued' | 'running' | 'done' | 'failed' | 'stopped'
export type Job = {
  id: string
  kind: string
  title: string
  params: Record<string, unknown>
  command: string[]
  status: JobStatus
  created: number
  started: number | null
  finished: number | null
  returncode: number | null
}
export type JobMetrics = { train: [number, number][]; valid: [number, number, number, number][] }
export type PdfDoc = { name: string; pages: number }

export type Overview = {
  files: number
  runs: number
  models: number
  default_model: string
  recent_runs: Run[]
}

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
  overview: () => request<Overview>('/api/overview'),
  files: () => request<FileItem[]>('/api/files'),
  upload: (files: File[]) => {
    const form = new FormData()
    files.forEach((file) => form.append('files', file))
    return request<FileItem[]>('/api/files', { method: 'POST', body: form })
  },
  deleteFile: (id: string) => request(`/api/files/${id}`, { method: 'DELETE' }),
  tasks: () => request<Task[]>('/api/tasks'),
  models: () => request<{ recognizers: Recognizer[]; paddle: PaddleModel[] }>('/api/models'),
  setDefault: (id: string) => request('/api/models/default', json({ id })),
  run: (body: { file_id: string; page: number; task: string; model: string }) => request<Run>('/api/runs', json(body)),
  runs: () => request<Run[]>('/api/runs'),
  getRun: (id: string) => request<Run>(`/api/runs/${id}`),
  runToLabels: (id: string) => request<{ id: string }>(`/api/runs/${id}/labels`, { method: 'POST' }),
  labelSets: () => request<LabelSet[]>('/api/labels'),
  labelLines: (set: string, offset: number, limit: number, q: string) =>
    request<{ total: number; all: number; items: LabelLine[] }>(
      `/api/labels/lines?${new URLSearchParams({ set, offset: String(offset), limit: String(limit), q })}`,
    ),
  editLabel: (set: string, index: number, text: string) =>
    request('/api/labels/line', { ...json({ set, index, text }), method: 'PUT' }),
  setRole: (set: string, role: SetRole) => request('/api/labels/role', { ...json({ set, role }), method: 'PUT' }),
  deleteLabel: (set: string, index: number) =>
    request<RemovedLine>(`/api/labels/line?${new URLSearchParams({ set, index: String(index) })}`, { method: 'DELETE' }),
  restoreLabel: (set: string, line: RemovedLine) => request('/api/labels/line', json({ set, ...line })),
  pdfDocs: (source: string) => request<PdfDoc[]>(`/api/pdf-docs?source=${source}`),
  jobKinds: () => request<Record<string, string>>('/api/job-kinds'),
  jobs: () => request<Job[]>('/api/jobs'),
  job: (id: string) => request<Job>(`/api/jobs/${id}`),
  createJob: (kind: string, params: Record<string, unknown>) => request<Job>('/api/jobs', json({ kind, params })),
  jobLog: (id: string) => request<{ text: string }>(`/api/jobs/${id}/log?tail=600`),
  jobMetrics: (id: string) => request<JobMetrics>(`/api/jobs/${id}/metrics`),
  stopJob: (id: string) => request(`/api/jobs/${id}/stop`, { method: 'POST' }),
}

// image (đường dẫn ảnh của dòng) nằm trong URL dù máy chủ chỉ đọc set và index: xoá hay chèn dòng làm số thứ tự trỏ
// sang ảnh khác, nếu URL chỉ có số thứ tự thì trình duyệt dùng lại ảnh cũ trong cache và ảnh lệch với chữ.
export const labelImageUrl = (set: string, index: number, image: string) =>
  `/api/labels/image?${new URLSearchParams({ set, index: String(index), image })}`

export const jobKindName: Record<string, string> = {
  make_lines: 'Sinh ảnh dòng chữ',
  pdf_lines: 'Cắt dòng thật từ PDF',
  finetune: 'Fine-tune VietOCR',
  score: 'Chấm điểm model',
  eval_fields: 'Đánh giá tìm chỗ điền',
  seal_check: 'Đánh giá tìm con dấu',
}

export const pageUrl = (fileId: string, page: number) => `/api/files/${fileId}/pages/${page}.png`

export function formatDate(seconds: number) {
  return new Date(seconds * 1000).toLocaleString('vi-VN', {
    day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

export function formatSize(bytes: number) {
  return bytes > 1024 ** 2 ? `${(bytes / 1024 ** 2).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`
}

export const taskName: Record<string, string> = {
  ocr: 'Đọc chữ cả trang',
  fields: 'Tìm chỗ điền số và ngày',
  seal: 'Tìm con dấu',
}
