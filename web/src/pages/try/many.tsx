// Chạy một model trên nhiều tệp (Figma: Many files). Chạy lần lượt để tệp nào xong xem được ngay; xong thì mỗi tệp một dòng trong bảng.
import { FileText, Play, X } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, pageUrl, type FileItem, type ModelId, type Suggested, type Trial, type TrialResult } from '../../api'
import { Box, Select, Table, Td, Title, Tr } from '../../components/kit'
import { Button, IconButton, Spinner } from '../../components/ui'
import { cut, msText, vnDate } from '../../lib'
import { useLoad } from '../../useLoad'
import { Ground } from './parts'
import { shown, waitTrial, ZONES } from './state'

// tên cột, cách lấy giá trị, bề rộng (bỏ trống thì cột giãn theo chỗ còn lại)
type Cell = [string, (result: TrialResult) => string | null, number?]
const field = (key: string): ((r: TrialResult) => string | null) => (r) => shown(key, (r.output[key] as Suggested)?.value)
// cột của bảng kết quả, theo model; ô null là Trát không tìm thấy
function columns(model: ModelId, sample?: TrialResult): Cell[] {
  if (model === 'trat-extract') return [['Số ký hiệu', field('symbolNumber'), 128], ['Ngày', field('documentDate'), 104], ['Loại', field('docType'), 100], ['Cơ quan', field('issuingOrgName'), 170], ['Trích yếu', field('abstractText')], ['Người ký', field('signerName'), 130]]
  if (model === 'trat-ocr') return [['Trang', (r) => String(r.pages?.length ?? 0), 80], ['Dòng', (r) => String(r.pages?.reduce((n, p) => n + p.lines.length, 0) ?? 0), 80], ['Chữ đầu trang', (r) => r.pages?.[0]?.text ?? null]]
  if (model === 'trat-summary') return [['Tóm tắt', (r) => String(r.output.summary)], ['Việc', (r) => String((r.output.actions as unknown[]).length), 70], ['Hạn gần nhất', (r) => vnDate((r.output.actions as { deadline: string | null }[]).map((a) => a.deadline).filter(Boolean).sort()[0]) || null, 120]]
  if (model === 'trat-sign-layout') return [['Tìm thấy', (r) => (r.output.zones as { kind: string; page: number }[]).map((z) => `${ZONES[z.kind] ?? z.kind} trang ${z.page}`).join(', ') || null]]
  const own = sample?.template?.groups.find((g) => !g.key)?.fields.slice(0, 6) ?? []
  return own.map((f) => [f.name, (r) => { const v = r.output[f.key]; return v ? (f.type === 'date' ? vnDate(String(v)) : String(v)) : null }])
}

export function Many({ model, files, trials, busy, bar, onCancel, onRemove, onOpen, onTrials, onBusy }: {
  model: ModelId; files: FileItem[]; trials: Record<string, Trial> | null; busy: boolean
  bar: (title: string, info: string, ...right: ReactNode[]) => ReactNode
  onCancel: () => void; onRemove: (id: string) => void; onOpen: (id: string) => void
  onTrials: (trials: Record<string, Trial>) => void; onBusy: (busy: boolean) => void
}) {
  const stop = useRef(false)
  const now = useRef<Record<string, Trial>>({})
  const [missing, setMissing] = useState(false)
  const templates = useLoad('shared:templates', () => (model === 'trat-form' ? api.shared('templates') : Promise.resolve(null)))
  const [template, setTemplate] = useState<string | null>(null)
  const chosen = template ?? localStorage.getItem('trat.try.template') ?? templates.data?.value[0]?.id ?? ''
  const pages = files.reduce((n, f) => n + f.pages, 0)

  async function run() {
    stop.current = false
    now.current = {}
    onTrials({})
    onBusy(true)
    const put = (trial: Trial) => { now.current = { ...now.current, [trial.file_id!]: trial }; onTrials(now.current) }
    for (const file of files) {
      if (stop.current) break
      try {
        const first = await api.startTrial({ model, file_id: file.id, options: model === 'trat-form' ? { template: chosen } : {} })
        put(first)
        put(await waitTrial(first, put))
      } catch (error) {
        toast.error(`${file.name}: ${(error as Error).message}`)
      }
    }
    onBusy(false)
  }
  function halt() {
    stop.current = true
    Object.values(now.current).filter((t) => t.status === 'running').forEach((t) => api.stopTrial(t.id))
  }

  const done = Object.values(trials ?? {}).filter((t) => t.status !== 'running')
  const cols = columns(model, done.find((t) => t.result)?.result ?? undefined)
  const rows = files.map((file) => { const trial = trials?.[file.id]; return { file, trial, cells: trial?.result && trial.status !== 'running' ? cols.map(([, get]) => get(trial.result!)) : null } })
  const holes = rows.reduce((n, r) => n + (r.cells?.filter((c) => c === null).length ?? 0), 0)

  function download() {
    const quote = (v: string | null) => `"${(v ?? '').replace(/"/g, '""').replace(/^([=+@-])/, "'$1")}"`
    const text = [['Tệp', ...cols.map(([n]) => n)], ...rows.filter((r) => r.cells).map((r) => [r.file.name, ...r.cells!])].map((line) => line.map(quote).join(',')).join('\r\n')
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([`\ufeff${text}`], { type: 'text/csv' }))
    link.download = `${model}.csv`
    link.click()
    URL.revokeObjectURL(link.href)
  }

  return (
    <>
      {bar(`${files.length} tệp đang chọn`, trials ? `xong ${done.length}` : `${pages} trang`,
        !busy && <Button size="sm" onClick={onCancel}>Bỏ chọn</Button>,
        busy ? <Button size="sm" onClick={halt}>Dừng</Button> : <Button variant={trials ? 'outline' : 'primary'} size="sm" disabled={!files.length || (model === 'trat-form' && !chosen)} onClick={run}>{!trials && <Play className="size-3.5 fill-current" aria-hidden />}{trials ? 'Chạy lại' : `Chạy ${files.length} tệp`}</Button>)}
      <Ground>
        {!trials ? (
          <>
            {model === 'trat-form' && templates.data && <div className="flex items-center gap-3"><span className="text-sm font-semibold">Điền theo khuôn</span><Select label="Khuôn" value={chosen} onChange={setTemplate} options={templates.data.value.map((t) => ({ id: t.id, name: t.name }))} /></div>}
            <div className="grid gap-5" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))' }}>
              {files.map((file) => (
                <Box key={file.id}>
                  <div className="h-[260px] overflow-hidden bg-white"><img src={pageUrl(file, 0)} alt="" className="w-full" loading="lazy" /></div>
                  <div className="flex items-center gap-2 py-2.5 pr-2 pl-4"><span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold">{file.name}</span><span className="text-[13px] text-muted-foreground">{file.pages} trang</span></span><IconButton label={`Bỏ ${file.name}`} onClick={() => onRemove(file.id)}><X className="size-4" aria-hidden /></IconButton></div>
                </Box>
              ))}
            </div>
            <p className="text-sm text-muted-foreground">Bấm thêm tệp ở cột trái để chọn. Trát chạy lần lượt, xong tệp nào xem được tệp ấy.</p>
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-baseline gap-3">
              <Title>{files.length} văn bản</Title>
              <span className="flex-1 text-[15px] text-muted-foreground">{done.length > 0 && holes > 0 && `${holes} ô không tìm thấy`}</span>
              {holes > 0 && <Button aria-pressed={missing} onClick={() => setMissing(!missing)}>{missing ? 'Hiện mọi dòng' : 'Chỉ hiện dòng thiếu'}</Button>}
              <Button disabled={!done.some((t) => t.result)} onClick={download}>Tải bảng</Button>
            </div>
            <Box>
              <Table min={900} columns={[{ name: 'Tệp', width: 190 }, ...cols.map(([name, , width]) => ({ name, width })), { name: 'Thời gian', width: 110 }]}>
                {rows.filter((r) => !missing || r.cells?.includes(null)).map(({ file, trial, cells }) => (
                  <Tr key={file.id} onClick={trial && trial.status !== 'running' ? () => onOpen(file.id) : undefined}>
                    <Td kind="strong" title={file.name}><span className="inline-flex max-w-full items-center gap-2"><FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden /><span className="truncate">{file.name}</span></span></Td>
                    {cells ? cells.map((cell, i) => <Td key={i} title={cell ?? undefined} kind={cell === null ? 'alert' : undefined}>{cell === null ? 'không thấy' : cut(cell, 140)}</Td>)
                      : cols.length ? <td colSpan={cols.length} className="px-3 text-muted-foreground">{!trial ? 'chờ tới lượt' : trial.status === 'running' ? <span className="inline-flex items-center gap-2"><Spinner className="text-primary" />{trial.progress?.now?.name ?? 'đang chạy'}</span> : trial.status === 'stopped' ? 'đã dừng' : <span className="font-medium text-primary">{trial.error}</span>}</td> : null}
                    <Td kind="muted">{trial?.ms ? msText(trial.ms) : ''}</Td>
                  </Tr>
                ))}
              </Table>
            </Box>
          </>
        )}
      </Ground>
    </>
  )
}
