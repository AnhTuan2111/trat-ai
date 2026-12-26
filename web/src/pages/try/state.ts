// Trạng thái dùng chung của trang Chạy thử: lần chạy đang xem (hỏi lại máy chủ tới khi xong), chấm kết quả, tên trường của từng model.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, type FileItem, type Mark, type ModelId, type Trial, type TrialResult } from '../../api'
import { keep, peek } from '../../cache'
import { today, vnDate } from '../../lib'

const POLL = 500

// Kết quả đã xong thì không đổi nữa (chỉ phần chấm đổi), nên có trong bộ nhớ thì khỏi hỏi lại
export function useTrial(id: string | null, onDone: () => void) {
  const [state, setState] = useState<{ id: string | null; trial: Trial | null; error: string | null }>({ id, trial: id ? peek<Trial>(`trial:${id}`) ?? null : null, error: null })
  if (state.id !== id) setState({ id, trial: id ? peek<Trial>(`trial:${id}`) ?? null : null, error: null })
  const done = useRef(onDone)
  useEffect(() => { done.current = onDone })

  useEffect(() => {
    if (!id) return
    const have = peek<Trial>(`trial:${id}`)
    if (have && have.status !== 'running') return
    let stopped = false
    let timer = 0
    const look = () => {
      api.trial(id).then((trial) => {
        keep(`trial:${id}`, trial)
        if (stopped) return
        setState({ id, trial, error: null })
        if (trial.status === 'running') timer = window.setTimeout(look, POLL)
        else done.current()
      }, (error: Error) => {
        if (!stopped) setState({ id, trial: null, error: error.message })
      })
    }
    look()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [id])

  const mark = useCallback(async (key: string, value: Mark | null) => {
    if (!id) return
    try {
      const marks = await api.mark(id, key, value)
      setState((old) => (old.id === id && old.trial ? { ...old, trial: keep(`trial:${id}`, { ...old.trial, marks }) } : old))
    } catch (error) {
      toast.error((error as Error).message)
    }
  }, [id])
  return { trial: state.id === id ? state.trial : null, error: state.error, mark }
}

// chờ một lần chạy tới khi xong, cho phép chạy lần lượt nhiều tệp và trò chuyện nhiều lượt
export async function waitTrial(first: Trial, tick?: (trial: Trial) => void, stopped?: () => boolean): Promise<Trial> {
  let trial = first
  while (trial.status === 'running') {
    if (stopped?.()) return trial
    await new Promise((resolve) => setTimeout(resolve, POLL))
    trial = await api.trial(trial.id)
    tick?.(trial)
  }
  return keep(`trial:${trial.id}`, trial)
}

// ---------- tên hiện của các trường ----------

export const EXTRACT_GROUPS: [string, [string, string][]][] = [
  ['Nhận dạng', [['symbolNumber', 'Số ký hiệu'], ['documentDate', 'Ngày ban hành'], ['docType', 'Loại văn bản'], ['abstractText', 'Trích yếu']]],
  ['Người ký', [['signerName', 'Người ký'], ['signerTitle', 'Chức vụ']]],
  ['Cơ quan', [['issuingOrgName', 'Cơ quan ban hành'], ['parentOrgName', 'Cơ quan chủ quản']]],
  ['Mức độ', [['urgency', 'Độ khẩn'], ['secrecy', 'Độ mật']]],
]
export const CLASSIFY: [string, string][] = [['docType', 'Loại văn bản'], ['field', 'Lĩnh vực'], ['urgency', 'Độ khẩn'], ['secrecy', 'Độ mật']]
export const ZONES: Record<string, string> = { SIGN: 'Chữ ký', STAMP: 'Con dấu', NUMBER: 'Ô số', DATE: 'Ô ngày', INITIAL: 'Ký nháy', ATTACH_REF: 'Kèm theo' }
export const LAYOUT_LINES: [string, string][] = [['numberLine', 'Dòng số'], ['dateLine', 'Dòng ngày'], ['endMark', 'Dấu kết thúc'], ['recipientsLine', 'Nơi nhận'], ['initialLine', 'Dòng ký nháy']]
export const KINDS: Record<string, string> = { incoming: 'Văn bản đến', outgoing: 'Văn bản đi' }

// giá trị của một trường trat-extract để hiện: ngày đổi sang ngày/tháng/năm
export const shown = (key: string, value: unknown) => (value === null || value === undefined ? null : /date/i.test(key) ? vnDate(String(value)) : String(value))

// ---------- những gì mỗi màn kết quả cần ----------

export type FileView = {
  file: FileItem
  trial: Trial
  result: TrialResult
  page: number
  setPage: (page: number) => void
  active: string | null
  setActive: (key: string | null) => void
  mark: (key: string, mark: Mark | null) => void
}

export type Workspace = {
  model: ModelId
  busy: boolean
  // lưu đầu vào vào mục đang mở rồi chạy; asNew hay chưa mở mục nào thì tạo mục mới
  run: (name: string, data: unknown, options?: Record<string, unknown>, asNew?: boolean) => Promise<void>
}
export const WorkspaceContext = createContext<Workspace | null>(null)
export const useWorkspace = () => useContext(WorkspaceContext)!

export const dayOf = (data: { today?: string }) => data.today ?? today()
export const pagesText = (file: FileItem) => `${file.kind === 'pdf' ? 'PDF' : 'Ảnh'}, ${file.pages} trang`
