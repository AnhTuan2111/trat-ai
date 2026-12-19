// Trang Chạy thử theo 8 màn "Playground" trong Figma (issue #38). Ba cột: tệp (ô tìm, rê chuột thì có nút xoá, ô thả
// tệp ở cuối), trang văn bản (chọn model, nút Chạy, chuyển trang, thu phóng ngay trên trang) và kết quả (thời gian từng
// bước, ô lọc, ba tab Trường, JSON, Gọi API). Vùng model tìm được tô vàng trên trang; rê chuột lên vùng hay lên dòng
// kết quả cùng key thì vùng có viền đỏ và nhãn đỏ. Máy chủ dựng đầu vào như hệ thống quản lý văn bản dựng
// (server/playground.py), nên kết quả giống khi chạy thật.
import { Box, Check, ChevronLeft, ChevronRight, ChevronsUpDown, FileImage, FileText, Maximize2, Minus, Play, Plus, X } from 'lucide-react'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, pageUrl, type FileItem, type ModelId, type ModelInfo, type Region, type TryResult } from '../api'
import { CodeBlock } from '../components/blocks'
import { DropZone } from '../components/DropZone'
import { ask } from '../components/Overlay'
import { Button, ChipGroup, cx, decimal, Empty, FilterChip, IconButton, SearchInput, SkeletonRows, Spinner, Tabs } from '../components/ui'
import { useSlidePill } from '../components/useSlidePill'
import { UPLOAD_MODELS } from '../models'
import { keep, loaders, peek } from '../cache'
import { FillBlock, FillBoxes } from './fill'
import { startFill, useFillCheck, type FillState } from './fillState'

type View = 'fields' | 'json' | 'api'
type Filter = 'all' | 'review' | 'empty'
type Row = { key: string; label: string; value: string | null; score?: number | null; group?: string }
type Suggested = { value: string; confidence: number } | null

// dưới mức này thì dòng kết quả mang ô phần trăm viền đỏ, nằm trong nhóm Cần kiểm tra lại
const REVIEW = 0.7
const EXTRACT: [string, string][] = [
  ['symbolNumber', 'Số ký hiệu'], ['documentDate', 'Ngày ban hành'], ['docType', 'Loại văn bản'], ['abstractText', 'Trích yếu'],
  ['signerName', 'Người ký'], ['signerTitle', 'Chức vụ người ký'], ['issuingOrgName', 'Cơ quan ban hành'],
  ['parentOrgName', 'Cơ quan chủ quản'], ['urgency', 'Độ khẩn'], ['secrecy', 'Độ mật'],
]
const CLASSIFY: [string, string][] = [['docType', 'Loại văn bản'], ['urgency', 'Độ khẩn'], ['secrecy', 'Độ mật'], ['field', 'Lĩnh vực']]
const ZONE_NAMES: Record<string, string> = { SIGN: 'Chữ ký', STAMP: 'Con dấu', NUMBER: 'Ô số', DATE: 'Ô ngày', INITIAL: 'Ký nháy', ATTACH_REF: 'Kèm theo' }
const LAYOUT: [string, string][] = [['numberLine', 'Dòng số'], ['dateLine', 'Dòng ngày'], ['endMark', 'Dấu kết thúc'], ['recipientsLine', 'Nơi nhận']]
// tên bước hiện dưới thanh thời gian
const STEP_NAMES: Record<string, string> = { 'trat-extract': 'Trích', 'trat-classify': 'Phân loại', 'trat-ocr': 'OCR', 'trat-sign-layout': 'Tìm vị trí', 'Đọc lớp text': 'Đọc lớp text' }
const ZOOM_MIN = 0.5
const ZOOM_MAX = 3

const secs = (n: number) => (n < 0.05 ? 'dưới 0,1 giây' : `${decimal(n)} giây`)
const pct = (score: number) => `${Math.round(score * 100)}%`

function rowsOf(result: TryResult): Row[] {
  const out = result.output as Record<string, unknown>
  if (result.model === 'trat-ocr') {
    return result.boxes.map((box, i) => ({ key: `line-${i}`, label: `Dòng ${i + 1}`, value: box.label, score: box.score ?? null }))
  }
  if (result.model === 'trat-sign-layout') {
    const text = (id: unknown) => (typeof id === 'string' ? result.line_text?.[id] ?? id : null)
    const zones = (out.zones as { page: number; kind: string; confidence: number }[]) ?? []
    const rows: Row[] = zones.map((zone, i) => ({
      key: `zone-${i}`, label: ZONE_NAMES[zone.kind] ?? zone.kind, value: `Trang ${zone.page}`, score: zone.confidence, group: 'Vùng đặt',
    }))
    for (const [key, label] of LAYOUT) rows.push({ key, label, value: text(out[key]), group: 'Dòng tìm được' })
    const blocks = (out.signBlocks as { titleLines: string[]; nameLine: string }[]) ?? []
    blocks.forEach((block, i) => rows.push({
      key: `block-${i}`, label: `Khối chữ ký ${i + 1}`, value: [...block.titleLines.map(text), text(block.nameLine)].filter(Boolean).join(' / '), group: 'Dòng tìm được',
    }))
    const initial = zones.find((zone) => zone.kind === 'INITIAL')
    rows.push({ key: 'initialLine', label: 'Dòng ký nháy', value: text(out.initialLine), score: initial?.confidence ?? undefined, group: 'Dòng tìm được' })
    return rows
  }
  const fields = result.model === 'trat-extract' ? EXTRACT : CLASSIFY
  return fields.map(([key, label]) => {
    const item = out[key] as Suggested
    return { key, label, value: item ? item.value : null, score: item ? item.confidence : null }
  })
}

const review = (row: Row) => typeof row.score === 'number' && row.score < REVIEW

function curl(request: Record<string, unknown>, short: boolean) {
  let body = JSON.stringify(request)
  if (short && body.length > 600) body = body.slice(0, 560) + '…'
  return `curl ${window.location.origin}/v1/chat/completions \\\n  -H "Authorization: Bearer $TRAT_API_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '${body.replace(/'/g, "'\\''")}'`
}

// ---------- cột tệp ----------

function FilesPanel({ files, selected, onSelect, onAdded, onDeleted }: {
  files: FileItem[]
  selected: string
  onSelect: (id: string) => void
  onAdded: (files: FileItem[]) => void
  onDeleted: (id: string) => void
}) {
  const [query, setQuery] = useState('')
  const shown = files.filter((file) => file.name.toLowerCase().includes(query.trim().toLowerCase()))
  // nền xám của tệp đang chọn trượt sang tệp mới; danh sách đổi (tìm, tải lên, xoá) thì đo lại
  const { box, pill } = useSlidePill<HTMLUListElement>('[aria-current="true"]', `${selected}|${shown.map((file) => file.id).join()}`, { radius: 8 })

  async function remove(file: FileItem) {
    const yes = await ask({ title: `Xoá tệp “${file.name}”?`, body: 'Tệp và ảnh các trang bị xoá khỏi máy chủ, không lấy lại được.', ok: 'Xoá tệp', danger: true })
    if (!yes) return
    try {
      await api.deleteFile(file.id)
      onDeleted(file.id)
    } catch (error) {
      toast.error((error as Error).message)
    }
  }

  return (
    <aside className="flex min-h-0 flex-col gap-2.5 border-r border-border bg-background px-3 pt-3 pb-4 max-lg:border-r-0 max-lg:border-b">
      <div className="flex h-8 items-center gap-2 pl-1">
        <h2 className="text-[13px] leading-5">Tệp</h2>
        <span className="measured text-xs text-muted-foreground">{files.length}</span>
      </div>
      <SearchInput placeholder="Tìm văn bản đã tải lên" value={query} onChange={(event) => setQuery(event.target.value)} aria-label="Tìm tệp" />
      <ul ref={box} className="relative min-h-0 flex-1 space-y-0.5 overflow-x-hidden overflow-y-auto">
        <span {...pill} className="slide-pill bg-card" />
        {shown.map((file) => {
          const Icon = file.kind === 'pdf' ? FileText : FileImage
          const current = file.id === selected
          return (
            <li key={file.id} className={cx('group relative flex h-[52px] items-center rounded-lg', !current && 'hover:bg-card focus-within:bg-card')}>
              <button
                type="button"
                onClick={() => onSelect(file.id)}
                aria-current={current || undefined}
                className="flex h-full min-w-0 flex-1 items-center gap-2.5 rounded-lg pr-9 pl-2.5 text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary"
              >
                <Icon className={cx('size-4 shrink-0', current ? 'text-primary' : 'text-muted-foreground')} aria-hidden />
                <span className="min-w-0">
                  <span className="block truncate text-[13px] font-medium">{file.name}</span>
                  <span className="block text-xs text-muted-foreground">{file.kind === 'pdf' ? 'PDF' : 'Ảnh'}, {file.pages} trang</span>
                </span>
              </button>
              <IconButton label={`Xoá ${file.name}`} onClick={() => remove(file)}
                className="absolute right-2 size-6 rounded-md bg-background opacity-0 group-hover:opacity-100 focus-visible:opacity-100">
                <X className="size-4" aria-hidden />
              </IconButton>
            </li>
          )
        })}
        {!shown.length && <li className="px-2.5 py-3 text-[13px] text-muted-foreground">Không có tệp nào khớp.</li>}
      </ul>
      <DropZone onUploaded={onAdded} />
    </aside>
  )
}

// ---------- chọn model ----------

function ModelPicker({ value, onChange, info }: { value: ModelId; onChange: (id: ModelId) => void; info: ModelInfo[] }) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const box = useRef<HTMLDivElement>(null)
  const version = (id: ModelId) => info.find((m) => m.id === id)?.active ?? ''

  useEffect(() => {
    if (!open) return
    const outside = (event: PointerEvent) => { if (!box.current?.contains(event.target as Node)) setOpen(false) }
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false) }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  const q = query.trim().toLowerCase()
  const shown = UPLOAD_MODELS.filter((m) => !q || `${m.id} ${m.title} ${m.group}`.toLowerCase().includes(q))
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => { setOpen(!open); setQuery('') }}
        className="press flex h-8 shrink-0 items-center gap-2 rounded-lg border border-input bg-background px-2.5 whitespace-nowrap hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
      >
        <Box className="size-4 text-muted-foreground" aria-hidden />
        <span className="measured text-[13px] font-medium">{value}</span>
        <span className="measured text-xs text-muted-foreground">{version(value)}</span>
        <ChevronsUpDown className="size-4 text-muted-foreground" aria-hidden />
      </button>
      {open && (
        <div className="tip-in absolute top-full left-0 z-20 mt-1.5 w-96 rounded-xl bg-background p-1.5 shadow-e3">
          <SearchInput autoFocus placeholder="Tìm model theo tên hay việc" value={query} onChange={(event) => setQuery(event.target.value)} aria-label="Tìm model" />
          <ul role="listbox" aria-label="Model" className="mt-1">
            {shown.map((m) => (
              <li key={m.id}>
                <p className="px-2.5 pt-2.5 pb-1 text-xs font-medium text-muted-foreground">{m.group}</p>
                <button
                  type="button"
                  role="option"
                  aria-selected={m.id === value}
                  onClick={() => { onChange(m.id); setOpen(false) }}
                  className={cx('flex h-12 w-full items-center gap-2.5 rounded-md px-2.5 text-left hover:bg-card focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary', m.id === value && 'bg-card')}
                >
                  <span className="min-w-0 flex-1">
                    <span className="measured block text-[13px] font-medium">{m.id}</span>
                    <span className="block text-xs text-muted-foreground">{m.title}</span>
                  </span>
                  <span className="measured text-xs text-muted-foreground">{version(m.id)}</span>
                  <span className="grid size-4 place-items-center">{m.id === value && <Check className="size-4 text-primary" aria-hidden />}</span>
                </button>
              </li>
            ))}
            {!shown.length && <li className="px-2.5 py-3 text-[13px] text-muted-foreground">Không có model nào khớp.</li>}
          </ul>
        </div>
      )}
    </div>
  )
}

// ---------- trang văn bản ----------

function DocCanvas({ url, regions, active, onActive, alt, overlay }: {
  url: string
  regions: Region[]
  active: string | null
  onActive: (key: string | null) => void
  alt: string
  // lớp vẽ thêm trên trang (ô ghi số, ngày), nhận bề rộng trang đang hiện theo pixel
  overlay?: (width: number) => ReactNode
}) {
  const canvas = useRef<HTMLDivElement>(null)
  const [fit, setFit] = useState(600)
  const [zoom, setZoom] = useState(1)

  // bề rộng trang ở 100%: vừa khung xem, tối đa 820. Đo ngay trước khung hình đầu (layout effect), không thì khung
  // hình đầu dùng bề rộng mặc định, tràn ngang rồi mới co lại, thanh cuộn ngang nháy một lần
  useLayoutEffect(() => {
    const el = canvas.current
    if (!el) return
    const measure = () => setFit(Math.min(el.clientWidth - 48, 820))
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  // Ctrl và lăn chuột (chụm hai ngón trên touchpad cũng gửi sự kiện này) thì phóng trang, các cột khác đứng yên
  useEffect(() => {
    const el = canvas.current
    if (!el) return
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey) return
      event.preventDefault()
      setZoom((z) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, z * Math.exp(-event.deltaY * 0.0015))))
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => el.removeEventListener('wheel', wheel)
  }, [])

  const step = (delta: number) => setZoom((z) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round((z + delta) * 10) / 10)))
  const tagged = new Set<string>()
  return (
    <div className="relative min-h-0 flex-1">
      <div ref={canvas} className="absolute inset-0 overflow-auto bg-muted">
        <div className="flex min-h-full min-w-fit justify-center p-6 pb-20">
          <div className="relative shrink-0 self-start bg-white shadow-e2" style={{ width: Math.max(fit, 200) * zoom }}>
            <img src={url} alt={alt} className="block w-full" draggable={false} />
            {/* dòng chéo, dòng dọc: tô đa giác theo bốn góc của dòng; lớp SVG phủ cả trang, toạ độ theo phần trăm */}
            <svg aria-hidden className="absolute inset-0 size-full" viewBox="0 0 100 100" preserveAspectRatio="none" style={{ pointerEvents: 'none' }}>
              {regions.map((region, i) => region.poly && (
                <polygon
                  key={i}
                  className="mark-poly"
                  data-active={active === region.key}
                  points={region.poly.map(([x, y]) => `${x},${y}`).join(' ')}
                  onPointerEnter={() => onActive(region.key)}
                  onPointerLeave={() => onActive(null)}
                />
              ))}
            </svg>
            {regions.map((region, i) => {
              const [x0, y0, x1, y1] = region.box
              const on = active === region.key
              const tag = on && !tagged.has(region.key)
              if (tag) tagged.add(region.key)
              const place = { left: `calc(${x0}% - 3px)`, top: `calc(${y0}% - 3px)` }
              // nhãn nằm ngoài lớp tô vàng: lớp tô pha màu kiểu multiply, nhãn thì giữ màu đỏ đặc
              return (
                <div key={i}>
                  {!region.poly && (
                    <div
                      className="mark"
                      data-active={on}
                      onPointerEnter={() => onActive(region.key)}
                      onPointerLeave={() => onActive(null)}
                      style={{ ...place, width: `calc(${x1 - x0}% + 6px)`, height: `calc(${y1 - y0}% + 6px)` }}
                    />
                  )}
                  {tag && <span className="mark-tag" style={place}>{region.label}</span>}
                </div>
              )
            })}
            {overlay?.(Math.max(fit, 200) * zoom)}
          </div>
        </div>
      </div>
      <div className="absolute bottom-4 left-1/2 flex h-10 -translate-x-1/2 items-center gap-0.5 rounded-[10px] bg-background px-1 shadow-e3">
        <IconButton label="Thu nhỏ" disabled={zoom <= ZOOM_MIN} onClick={() => step(-0.1)}><Minus className="size-4" aria-hidden /></IconButton>
        <span className="measured w-12 text-center text-[13px] font-medium" aria-live="polite">{Math.round(zoom * 100)}%</span>
        <IconButton label="Phóng to" disabled={zoom >= ZOOM_MAX} onClick={() => step(0.1)}><Plus className="size-4" aria-hidden /></IconButton>
        <span className="mx-1 h-5 w-px bg-border" aria-hidden />
        <IconButton label="Vừa khung" onClick={() => setZoom(1)}><Maximize2 className="size-4" aria-hidden /></IconButton>
      </div>
    </div>
  )
}

// ---------- cột kết quả ----------

function Timing({ result }: { result: TryResult }) {
  // bước đọc chữ (OCR, lớp text) màu đen, bước model màu đỏ
  const reading = (name: string) => name.startsWith('trat-ocr trang') || name === 'Đọc lớp text' || (name === 'trat-ocr' && result.model !== 'trat-ocr')
  const label = (name: string) => (name.startsWith('trat-ocr trang') ? name.replace('trat-ocr', 'OCR') : STEP_NAMES[name] ?? name)
  return (
    <>
      {result.steps.length > 1 && (
        <>
          <div className="flex h-1.5 gap-0.5 overflow-hidden rounded-full" aria-hidden>
            {result.steps.map((step, i) => (
              <span key={i} className={reading(step.name) ? 'bg-foreground' : 'bg-primary'} style={{ flexGrow: step.seconds || 0.001, minWidth: 3 }} />
            ))}
          </div>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
            {result.steps.map((step, i) => (
              <span key={i} className="flex items-center gap-1.5">
                <span className={cx('size-2 rounded-[2px]', reading(step.name) ? 'bg-foreground' : 'bg-primary')} aria-hidden />
                {label(step.name)} {secs(step.seconds)}
              </span>
            ))}
          </p>
        </>
      )}
    </>
  )
}

// cột đầu: tên trường rộng 8rem; kết quả OCR chỉ có "Dòng 1" tới "Dòng 100" nên 4.5rem là đủ (Figma: Result row, Kind=Line)
const firstColumn = (model: string) => (model === 'trat-ocr' ? 'w-18' : 'w-32')

function ResultRow({ row, active, onActive, first }: { row: Row; active: boolean; onActive: (key: string | null) => void; first: string }) {
  return (
    <div
      onPointerEnter={() => onActive(row.key)}
      onPointerLeave={() => onActive(null)}
      className={cx('flex items-start gap-4 border-b border-border py-2.5 pr-4 pl-4 transition-colors duration-(--dur-micro)', active && 'bg-card')}
    >
      <span className={cx(first, 'shrink-0 text-[13px] leading-5 text-muted-foreground')}>{row.label}</span>
      <span className={cx('min-w-0 flex-1 text-sm leading-5 break-words', row.value === null ? 'text-muted-foreground' : 'font-medium')}>{row.value ?? 'không tìm thấy'}</span>
      <span className="flex w-14 shrink-0 justify-end">
        {typeof row.score === 'number' && (review(row)
          ? <span className="measured rounded-[4px] border border-primary px-[5px] text-xs leading-[18px] font-medium text-primary">{pct(row.score)}</span>
          : <span className="measured text-xs leading-5 text-muted-foreground">{pct(row.score)}</span>)}
      </span>
    </div>
  )
}

function Results({ result, running, model, active, onActive, extra }: {
  result: TryResult | null
  running: boolean
  model: ModelId
  active: string | null
  onActive: (key: string | null) => void
  // khối chen giữa phần tóm tắt và các tab (khối "Số và ngày" của trat-sign-layout)
  extra?: ReactNode
}) {
  const [view, setView] = useState<View>('fields')
  const [filter, setFilter] = useState<Filter>('all')
  const rows = useMemo(() => (result ? rowsOf(result) : []), [result])
  useEffect(() => setFilter('all'), [result])

  if (running) return <SkeletonRows rows={8} columns={2} />
  if (!result) {
    return <Empty title="Chưa chạy.">Bấm Chạy để gửi tệp này cho {model}. OCR một trang trên máy chủ mất khoảng 10 tới 20 giây.</Empty>
  }

  const total = result.steps.reduce((sum, step) => sum + step.seconds, 0)
  const counts = { all: rows.length, review: rows.filter(review).length, empty: rows.filter((r) => r.value === null).length }
  const shown = rows.filter((row) => filter === 'all' || (filter === 'review' ? review(row) : row.value === null))
  const first = result.model === 'trat-ocr' ? 'Dòng' : result.model === 'trat-sign-layout' ? 'Vùng' : 'Trường'
  let note: ReactNode = null
  if (result.model === 'trat-ocr') note = `${rows.length} dòng trên trang ${result.page + 1}`
  if (result.model === 'trat-sign-layout' && result.pages) {
    const overall = (result.output as { confidence?: number | null }).confidence
    note = `Gửi trang ${result.pages.map((p) => p + 1).join(', ')} cho model.${overall == null ? '' : ` Độ tin cậy chung ${pct(overall)}`}`
  }
  return (
    <>
      <div className="space-y-2.5 px-4 pt-4 pb-3">
        <div className="flex items-center">
          <h2 className="text-base">Kết quả</h2>
          <span className="flex-1" />
          <span className="measured text-[13px] font-medium">{secs(total)}</span>
        </div>
        <Timing result={result} />
        {note && <p className="text-xs text-muted-foreground">{note}</p>}
      </div>
      {extra}
      <Tabs label="Dạng kết quả" value={view} onChange={setView} className="border-b border-border px-4"
        items={[{ id: 'fields', name: first }, { id: 'json', name: 'JSON' }, { id: 'api', name: 'Gọi API' }]} />
      {view === 'fields' && (
        <>
          <ChipGroup value={filter} className="flex flex-wrap gap-1.5 px-4 py-3">
            <FilterChip label="Tất cả" count={counts.all} active={filter === 'all'} onClick={() => setFilter('all')} />
            {counts.review > 0 && <FilterChip label="Cần kiểm tra lại" count={counts.review} active={filter === 'review'} onClick={() => setFilter('review')} />}
            {counts.empty > 0 && <FilterChip label="Không tìm thấy" count={counts.empty} active={filter === 'empty'} onClick={() => setFilter('empty')} />}
          </ChipGroup>
          <div className="flex gap-4 border-y border-border bg-card px-4 py-2 text-xs font-medium text-muted-foreground">
            <span className={cx(firstColumn(result.model), 'shrink-0')}>{first}</span>
            <span className="flex-1">{result.model === 'trat-ocr' ? 'Chữ đọc được' : result.model === 'trat-sign-layout' ? 'Vị trí' : 'Giá trị'}</span>
            <span className="w-14 text-right">Tin cậy</span>
          </div>
          {!shown.length && <p className="px-4 py-3 text-[13px] text-muted-foreground">Không có dòng nào.</p>}
          {shown.map((row, i) => {
            const head = row.group && row.group !== shown[i - 1]?.group ? row.group : null
            return (
              <div key={row.key}>
                {head && <p className="flex items-center gap-2 px-4 pt-3.5 pb-1.5 text-[13px] font-semibold">{head}<span className="measured text-xs font-normal text-muted-foreground">{rows.filter((r) => r.group === head).length}</span></p>}
                <ResultRow row={row} active={active === row.key} onActive={onActive} first={firstColumn(result.model)} />
              </div>
            )
          })}
        </>
      )}
      {view === 'json' && (
        <div className="p-4"><CodeBlock copy={JSON.stringify(result.output, null, 2)}>{JSON.stringify(result.output, null, 2)}</CodeBlock></div>
      )}
      {view === 'api' && (
        <div className="space-y-2.5 p-4">
          <p className="text-[13px] font-medium">Request</p>
          <CodeBlock copy={curl(result.request, false)}>{curl(result.request, true)}</CodeBlock>
          <p className="text-[13px] font-medium">Response</p>
          <CodeBlock>{JSON.stringify(result.output, null, 2)}</CodeBlock>
        </div>
      )}
    </>
  )
}

// ---------- trang ----------

// tệp, model, trang đang xem và kết quả lần chạy cuối, giữ lại khi rời trang Chạy thử để quay lại thấy y như lúc đi
const kept: { fileId: string; model: ModelId; page: number; result: TryResult | null } = {
  fileId: '', model: 'trat-extract', page: 0, result: null,
}

export function PlaygroundPage() {
  const [files, setFiles] = useState<FileItem[] | null>(() => peek<FileItem[]>('files') ?? null)
  const [fileId, setFileId] = useState(() => kept.fileId || peek<FileItem[]>('files')?.[0]?.id || '')
  const [model, setModel] = useState<ModelId>(kept.model)
  const [page, setPage] = useState(kept.page)
  const [result, setResult] = useState<TryResult | null>(kept.result)
  const [running, setRunning] = useState(false)
  const [active, setActive] = useState<string | null>(null)
  const [info, setInfo] = useState<ModelInfo[]>(() => peek<ModelInfo[]>('models') ?? [])
  // ghi số, ngày (issue #52): bắt đầu lại mỗi khi có kết quả trat-sign-layout mới
  const [fill, setFill] = useState<FillState | null>(() => (kept.result?.fill ? startFill(kept.result.fill) : null))
  const [fillFor, setFillFor] = useState(result)
  if (fillFor !== result) {
    setFillFor(result)
    setFill(result?.fill ? startFill(result.fill) : null)
  }
  const changeFill = (change: Partial<FillState>) => setFill((f) => (f ? { ...f, ...change } : f))

  useEffect(() => {
    loaders.files().then((list) => {
      keep('files', list)
      setFiles(list)
      // tệp đang chọn đã bị xoá ở nơi khác thì chọn tệp đầu
      setFileId((id) => (list.some((file) => file.id === id) ? id : list[0]?.id ?? ''))
    }).catch((error) => toast.error(error.message))
    loaders.models().then((list) => setInfo(keep('models', list))).catch(() => undefined)
  }, [])
  useEffect(() => {
    Object.assign(kept, { fileId, model, page, result })
  }, [fileId, model, page, result])
  useEffect(() => {
    if (files) keep('files', files)
  }, [files])
  // kết quả gắn với tệp và model, nên đổi một trong hai thì bỏ kết quả; lần đầu dựng trang thì giữ kết quả đã nhớ.
  // Đổi trang thì giữ, vùng của trang nào hiện ở trang đó
  const pair = useRef(`${fileId}|${model}`)
  useEffect(() => {
    if (pair.current === `${fileId}|${model}`) return
    pair.current = `${fileId}|${model}`
    setResult(null)
  }, [fileId, model])

  const file = files?.find((item) => item.id === fileId)
  useFillCheck(file?.id, fill, changeFill)

  function added(saved: FileItem[]) {
    setFiles((list) => [...saved, ...(list ?? [])])
    if (saved[0]) {
      setFileId(saved[0].id)
      setPage(0)
    }
  }

  function deleted(id: string) {
    const rest = (files ?? []).filter((item) => item.id !== id)
    setFiles(rest)
    if (id === fileId) {
      setFileId(rest[0]?.id ?? '')
      setPage(0)
    }
  }

  async function run() {
    if (!file) return
    setRunning(true)
    try {
      const done = await api.tryModel(file.id, model, page)
      // đã rời trang Chạy thử lúc model đang chạy thì vẫn nhớ kết quả, quay lại là thấy
      if (kept.fileId === file.id && kept.model === model) kept.result = done
      setResult(done)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setRunning(false)
    }
  }

  if (files === null) {
    return <div className="grid flex-1 place-items-center text-muted-foreground"><Spinner className="size-5" /></div>
  }
  if (!files.length) {
    return (
      <div className="grid flex-1 place-items-center bg-muted p-6">
        <div className="w-full max-w-md rounded-card bg-background p-6 shadow-e1">
          <h1 className="mb-4 text-2xl">Chạy thử</h1>
          <DropZone large onUploaded={added} />
        </div>
      </div>
    )
  }

  // ô số, ô ngày, dòng số, dòng ngày của trang đầu đã vẽ bằng ô ghi số, ngày nên bỏ khỏi các vùng tô vàng
  const regions = (result?.regions ?? []).filter((region) => region.page === page && !(fill && page === 0 && ['Ô số', 'Ô ngày', 'Dòng số', 'Dòng ngày'].includes(region.label)))
  const unsigned = model === 'trat-sign-layout'
  const written = fill?.written && page === 0 ? fill.written.url : null
  return (
    <div className="grid min-h-0 flex-1 lg:h-[calc(100svh-var(--topbar))] lg:flex-none lg:grid-cols-[240px_minmax(0,1fr)_400px] xl:grid-cols-[264px_minmax(0,1fr)_460px] 2xl:grid-cols-[264px_minmax(0,1fr)_520px]">
      <FilesPanel files={files} selected={fileId} onSelect={(id) => { setFileId(id); setPage(0) }} onAdded={added} onDeleted={deleted} />

      <section className="flex min-h-[70svh] min-w-0 flex-col bg-background lg:min-h-0" aria-label="Trang văn bản">
        <div className="flex h-12 shrink-0 items-center gap-2 border-b border-border pr-3 pl-4">
          <ModelPicker value={model} onChange={setModel} info={info} />
          <Button variant="primary" size="sm" busy={running} disabled={!file} onClick={run}>
            {!running && <Play className="size-4" aria-hidden />}
            {running ? 'Đang chạy' : 'Chạy'}
          </Button>
          <span className="flex-1" />
          {file && (
            <>
              <IconButton label="Trang trước" disabled={page === 0} onClick={() => setPage(page - 1)}><ChevronLeft className="size-4" aria-hidden /></IconButton>
              <span className="measured text-[13px] whitespace-nowrap">Trang {page + 1}/{file.pages}</span>
              <IconButton label="Trang sau" disabled={page >= file.pages - 1} onClick={() => setPage(page + 1)}><ChevronRight className="size-4" aria-hidden /></IconButton>
            </>
          )}
        </div>
        {file && (
          <DocCanvas
            key={file.id}
            url={written ?? pageUrl(file, page, unsigned)}
            alt={`${file.name}, trang ${page + 1}`}
            regions={written ? [] : regions}
            active={active}
            onActive={setActive}
            overlay={fill && page === 0 && !fill.written && result
              ? (width) => <FillBoxes state={fill} set={changeFill} pageWidth={width} imageWidth={result.image.width} imageHeight={result.image.height} />
              : undefined}
          />
        )}
      </section>

      <section className="min-h-0 min-w-0 overflow-y-auto border-l border-border bg-background max-lg:border-l-0 max-lg:border-t" aria-label="Kết quả">
        <Results result={result} running={running} model={model} active={active} onActive={setActive}
          extra={fill && file && (
            <FillBlock file={file} state={fill} set={changeFill}
              onWritten={(url, signed, info) => changeFill({ written: { url, signed }, info, busy: false })}
              onUndone={() => changeFill({ written: null })} />
          )} />
      </section>
    </div>
  )
}
