// Ghi số và ngày ban hành vào văn bản ở trang Chạy thử khi chọn trat-sign-layout (issue #52), theo hai hàng dưới của Flow 05 trong
// Figma. Hai phần:
//   FillBlock  khối "Số và ngày" ở cột kết quả: ô Số (kèm ô Ký hiệu khi ký hiệu in còn dở), ba nút chọn Ngày, Tháng,
//              Năm mở bảng chọn nên không chọn được ngày không có thật, ô Địa danh khi văn bản để trống, ba nút
//   FillBoxes  các chỗ trống vẽ trên trang đầu, bên trong là chữ sẽ ghi, cùng phông, cỡ, màu với chữ in và đặt trên
//              đường chân chữ của hàng, như máy chủ sẽ ghi (trat/fill.py)
// Máy chủ tách chỗ trống, thêm số 0 theo Nghị định 30 và tính đường chân chữ; trang gửi số, ngày, ô đã kéo lên
// /api/fill/check sau mỗi lần đổi rồi vẽ lại theo kết quả.
import { Check, ChevronDown, CircleAlert, Download } from 'lucide-react'
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, filledUrl, type Box, type FileItem, type FillFont, type FillHint, type FillInfo, type FillSlot, type SlotKey } from '../../api'
import { Button, buttonClass, cx } from '../../components/ui'
import { daysIn, fillValues, numberLocked, partLocked, pendingSlots, printedDate, type DateParts, type FillState } from './fillState'

const TAGS: Record<SlotKey, string> = {
  NUMBER: 'Số', SYMBOL: 'Ký hiệu', PLACE: 'Địa danh', DAY: 'Ngày', MONTH: 'Tháng', YEAR: 'Năm', NUMBER_LINE: 'Dòng số', DATE_LINE: 'Dòng ngày',
}
const WEEKDAYS = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN']

// ---------- khối "Số và ngày" ----------

function Head({ label, meta, hints, done, error }: { label: string; meta: string; hints: FillHint[]; done?: boolean; error?: boolean }) {
  return (
    <div className="flex items-center gap-1">
      <span className="text-[13px] font-semibold">{label}</span>
      {/* icon đỏ chỉ hiện khi dòng in trên văn bản lệch thể thức, rê chuột thì hiện các chỗ lệch */}
      {hints.length > 0 && (
        <span tabIndex={0} title={hints.map((h) => h.text).join('\n')} className="grid size-5 place-items-center rounded-full focus-visible:outline-2 focus-visible:outline-primary">
          <CircleAlert className="size-3.5 text-primary" aria-label="Lệch thể thức" />
        </span>
      )}
      <span className="flex-1" />
      {done && <Check className="size-3.5 text-primary" aria-hidden />}
      <span className={cx('text-xs', done || error ? 'font-medium text-primary' : 'text-muted-foreground')}>{meta}</span>
    </div>
  )
}

// ô nhập có chữ in sẵn đứng trước hay sau, chỉ để xem: "5" trước "/QĐ-TĐC", "UBND" sau "BC-"
function Affix({ value, onChange, prefix, suffix, placeholder, locked, disabled, label, numeric }: {
  value: string
  onChange: (value: string) => void
  prefix?: string
  suffix?: string
  placeholder?: string
  locked?: boolean
  disabled?: boolean
  label: string
  numeric?: boolean
}) {
  return (
    <label className={cx('input flex min-w-0 flex-1 items-center gap-0.5 focus-within:border-primary', locked && 'bg-muted')}>
      {prefix && <span className="shrink-0 text-sm text-muted-foreground">{prefix}</span>}
      <input
        aria-label={label}
        className="min-w-0 flex-1 bg-transparent text-sm font-medium outline-none disabled:text-muted-foreground"
        inputMode={numeric ? 'numeric' : 'text'}
        placeholder={placeholder}
        value={value}
        disabled={locked || disabled}
        onChange={(event) => onChange(numeric ? event.target.value.replace(/\D/g, '').slice(0, 9) : event.target.value)}
      />
      {suffix && <span className="shrink-0 text-sm text-muted-foreground">{suffix}</span>}
    </label>
  )
}

// nút mở bảng chọn ngày, tháng hay năm; bảng là lớp nổi ngay dưới nút
function Picker({ label, text, open, onOpen, error, locked, wide, children }: {
  label: string
  text: string | null
  open: boolean
  onOpen: (open: boolean) => void
  error?: boolean
  locked?: boolean
  wide?: boolean
  children: ReactNode
}) {
  return (
    <div className="relative min-w-0 flex-1">
      <button
        type="button"
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        disabled={locked}
        onClick={() => onOpen(!open)}
        className={cx('input flex items-center gap-1 text-left text-sm', locked && 'bg-muted text-muted-foreground',
          (open || error) && 'border-primary', error && 'text-primary', !text && !error && 'text-muted-foreground')}
      >
        <span className={cx('min-w-0 flex-1 truncate', text && 'font-medium')}>{text ?? label}</span>
        {!locked && <ChevronDown className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
      </button>
      {open && (
        <div role="dialog" aria-label={`Chọn ${label.toLowerCase()}`}
          className={cx('tip-in absolute top-full left-0 z-20 mt-1.5 rounded-[10px] bg-background p-2 shadow-e3', wide ? 'w-max' : 'w-full min-w-28')}>
          {children}
        </div>
      )}
    </div>
  )
}

function Cell({ label, selected, today, onClick, wide }: { label: string; selected: boolean; today?: boolean; onClick: () => void; wide?: boolean }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={selected}
      className={cx('press grid h-8 place-items-center rounded-md text-[13px] focus-visible:outline-2 focus-visible:outline-primary',
        wide ? 'w-full px-2' : 'w-9', selected ? 'bg-inverse font-medium text-inverse-foreground' : 'hover:bg-muted',
        today && !selected && 'border border-input font-medium')}>
      {label}
    </button>
  )
}

// bảng ngày của một tháng: chỉ có những ngày tháng đó có, xếp theo thứ như lịch; chưa chọn tháng thì đủ 31 ngày
function DayGrid({ date, onPick }: { date: DateParts; onPick: (day: number) => void }) {
  const count = daysIn(date.month, date.year)
  const first = date.month ? (new Date(date.year ?? 2024, date.month - 1, 1).getDay() + 6) % 7 : 0
  const [now] = useState(() => new Date())
  const isToday = (d: number) => date.month === now.getMonth() + 1 && date.year === now.getFullYear() && d === now.getDate()
  return (
    <div className="grid grid-cols-7">
      {date.month && WEEKDAYS.map((w) => <span key={w} className="grid h-6 w-9 place-items-center text-xs text-muted-foreground">{w}</span>)}
      {Array.from({ length: first }, (_, i) => <span key={`b${i}`} />)}
      {Array.from({ length: count }, (_, i) => i + 1).map((d) => (
        <Cell key={d} label={String(d)} selected={date.day === d} today={isToday(d)} onClick={() => onPick(d)} />
      ))}
    </div>
  )
}

export function FillBlock({ file, trialId, state, set, onWritten, onUndone }: {
  file: FileItem
  trialId: string
  state: FillState
  set: (change: Partial<FillState>) => void
  onWritten: (url: string, signed: boolean, info: FillInfo) => void
  onUndone: () => void
}) {
  const [open, setOpen] = useState<'day' | 'month' | 'year' | null>(null)
  const box = useRef<HTMLElement>(null)
  useEffect(() => {
    if (!open) return
    const outside = (event: PointerEvent) => { if (!box.current?.querySelector('[aria-expanded="true"]')?.parentElement?.contains(event.target as Node)) setOpen(null) }
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(null) }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  const { info } = state
  const num = info.number
  const dat = info.date
  const nLocked = numberLocked(state)
  const lock = { day: partLocked(state, 'DAY'), month: partLocked(state, 'MONTH'), year: partLocked(state, 'YEAR') }
  const printed = printedDate(info)
  const shown = { day: lock.day ? printed.day : state.date.day, month: lock.month ? printed.month : state.date.month, year: lock.year ? printed.year : state.date.year }
  const symbolSlot = num.slots.SYMBOL
  const placeSlot = dat.slots.PLACE
  const showSymbol = !!symbolSlot || num.line
  const showPlace = dat.line || (!!placeSlot && !placeSlot.filled)
  const written = !!state.written
  const pending = pendingSlots(state)
  const ready = pending.length > 0 && !info.errors.length
  const [thisYear] = useState(() => new Date().getFullYear())
  const years = [...new Set([thisYear - 1, thisYear, thisYear + 1, ...(printed.year ? [printed.year] : [])])].sort()

  // đổi tháng, năm mà ngày đã chọn không còn trong tháng đó thì xoá ngày, ô Ngày viền đỏ cho người dùng chọn lại
  function setDate(next: DateParts) {
    let cleared: number | null = null
    if (next.day && next.day > daysIn(next.month, next.year)) {
      cleared = next.day
      next = { ...next, day: null }
    }
    set({ date: next, dayCleared: cleared ?? (next.day ? null : state.dayCleared) })
  }

  function today() {
    const d = new Date()
    setDate({ day: d.getDate(), month: d.getMonth() + 1, year: d.getFullYear() })
  }

  let nMeta = num.slots.NUMBER?.filled ? 'Đã có trên văn bản' : 'Còn trống'
  if (num.line) nMeta = 'Văn bản không có dòng số'
  if (state.editNumber) nMeta = `Thay cho ${num.slots.NUMBER?.current ?? ''}`
  let dMeta = lock.day && lock.month && lock.year ? 'Đã có trên văn bản' : lock.month && !lock.day ? 'Ngày còn trống' : 'Còn trống'
  if (dat.line) dMeta = 'Văn bản không có dòng ngày'
  if (state.editDate) dMeta = `Thay cho ${[printed.day, printed.month, printed.year].filter(Boolean).join('/')}`
  const cleared = state.dayCleared && shown.month ? `Tháng ${shown.month} không có ngày ${state.dayCleared}, chọn lại ngày` : null
  const dError = info.errors[0] ?? cleared
  const wroteNumber = written && pending.some(([k]) => k === 'NUMBER' || k === 'SYMBOL' || k === 'NUMBER_LINE')
  const wroteDate = written && pending.some(([k]) => k !== 'NUMBER' && k !== 'SYMBOL' && k !== 'NUMBER_LINE')
  const suffix = !showSymbol && num.symbol ? `/${num.symbol}` : undefined
  const prefix = symbolSlot?.prefix ?? ''

  async function write() {
    set({ busy: true })
    try {
      const done = await api.fillWrite(trialId, fillValues(state))
      onWritten(done.url, done.signed, done.fill)
      if (done.signed) toast('Tệp đã ký số: Trát ghi nối vào cuối tệp, trình đọc PDF sẽ báo có thay đổi sau khi ký.')
    } catch (error) {
      toast.error((error as Error).message)
      set({ busy: false })
    }
  }

  async function undo() {
    try {
      await api.fillUndo(file.id)
      onUndone()
    } catch (error) {
      toast.error((error as Error).message)
    }
  }

  return (
    <section ref={box} className="space-y-[22px] border-b border-border px-5 pt-5 pb-6" aria-label="Số và ngày">
      <div className="space-y-1.5">
        <Head label="Số ký hiệu" meta={wroteNumber ? 'Đã ghi' : nMeta} done={wroteNumber} hints={num.hints} />
        <div className="flex items-center gap-2">
          <Affix label="Số" numeric value={nLocked ? num.slots.NUMBER?.current ?? '' : state.number} locked={nLocked} disabled={state.busy || written}
            placeholder="Số được cấp" suffix={suffix} onChange={(number) => set({ number })} />
          {showSymbol && (
            <>
              <span className="text-sm text-muted-foreground">/</span>
              <Affix label="Ký hiệu" prefix={prefix || undefined} value={state.symbol.slice(prefix.length)} disabled={state.busy || written || nLocked}
                placeholder={prefix ? 'UBND' : 'QĐ-UBND'} onChange={(rest) => set({ symbol: prefix + rest.toUpperCase() })} />
            </>
          )}
          {nLocked && <Button onClick={() => set({ editNumber: true })}>Đổi</Button>}
        </div>
      </div>
      <div className="space-y-1.5">
        <Head label="Ngày ban hành" meta={dError ?? (wroteDate ? 'Đã ghi' : dMeta)} done={wroteDate && !dError} error={!!dError} hints={dat.hints} />
        <div className="flex items-center gap-2">
          <Picker label="Ngày" text={shown.day ? String(shown.day).padStart(2, '0') : null} open={open === 'day'} error={!!cleared}
            locked={lock.day || written} wide onOpen={(o) => setOpen(o ? 'day' : null)}>
            <div className="w-max"><DayGrid date={shown} onPick={(day) => { setDate({ ...state.date, day }); setOpen(null) }} /></div>
          </Picker>
          <Picker label="Tháng" text={shown.month ? String(shown.month) : null} open={open === 'month'} locked={lock.month || written}
            onOpen={(o) => setOpen(o ? 'month' : null)}>
            <div className="grid grid-cols-3 gap-0.5">
              {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
                <Cell key={m} wide label={String(m)} selected={state.date.month === m} onClick={() => { setDate({ ...state.date, month: m }); setOpen(null) }} />
              ))}
            </div>
          </Picker>
          <Picker label="Năm" text={shown.year ? String(shown.year) : null} open={open === 'year'} locked={lock.year || written}
            onOpen={(o) => setOpen(o ? 'year' : null)}>
            <div className="grid gap-0.5">
              {years.map((y) => (
                <Cell key={y} wide label={String(y)} selected={state.date.year === y} onClick={() => { setDate({ ...state.date, year: y }); setOpen(null) }} />
              ))}
            </div>
          </Picker>
          {lock.day || lock.month
            ? <Button disabled={state.busy || written} title="Sửa cả phần ngày, tháng, năm đã in" onClick={() => set({ editDate: true, date: { ...printed, day: printed.day ?? state.date.day } })}>Đổi</Button>
            : <Button disabled={state.busy || written} onClick={today}>Hôm nay</Button>}
        </div>
      </div>
      {showPlace && (
        <div className="space-y-1.5">
          <Head label="Địa danh" meta={written && pending.some(([k]) => k === 'PLACE' || k === 'DATE_LINE') ? 'Đã ghi' : 'Còn trống'} done={written && pending.some(([k]) => k === 'PLACE' || k === 'DATE_LINE')} hints={[]} />
          <Affix label="Địa danh" value={state.place} placeholder="Hà Nội" disabled={state.busy || written} onChange={(place) => set({ place })} />
        </div>
      )}
      <div className="flex items-center gap-2">
        <Button variant="primary" busy={state.busy} disabled={!ready || written} onClick={write}>Ghi lên văn bản</Button>
        <Button disabled={!written || state.busy} onClick={undo}>Hoàn tác</Button>
        <a href={written ? filledUrl(file) : undefined} download aria-disabled={!written || undefined} className={buttonClass('outline')}>
          <Download className="size-4" aria-hidden />Tải bản đã ghi
        </a>
      </div>
    </section>
  )
}

// ---------- các chỗ trống trên trang ----------

// đo bề rộng chữ Tinos để canh, thu chữ như máy chủ (trat/fill.py layout)
let measure: CanvasRenderingContext2D | null = null
function perPx(text: string, font: FillFont) {
  measure ??= document.createElement('canvas').getContext('2d')
  if (!measure) return 0.5 * text.length
  measure.font = `${font.italic ? 'italic ' : ''}${font.bold ? 700 : 400} 100px Tinos`
  return measure.measureText(text).width / 100
}

// cỡ chữ, x bắt đầu chữ, khoảng x ô trắng phủ (pixel trên trang đang hiện); cùng luật với trat/fill.py layout
function layoutPx(slot: FillSlot, font: FillFont, text: string, pageW: number, pxPerPt: number, line: boolean) {
  const x0 = (slot.box[0] / 100) * pageW
  const x1 = (slot.box[2] / 100) * pageW
  let size = font.size * pxPerPt
  const per = perPx(text, font)
  const grow = slot.grow || line
  if (slot.align === 'center' || (slot.align === 'right' && !grow)) {
    const room = x1 - x0 - (slot.align === 'center' ? 0.3 : 0.25) * size
    if (per * size > room) size = Math.max(0.9 * size, room / per)
  } else if (!grow && per * size > x1 - x0) size = (x1 - x0) / per
  const length = per * size
  const x = slot.align === 'left' ? x0 : slot.align === 'right' ? x1 - length : (x0 + x1 - length) / 2
  return { size, x, r0: Math.min(x0, x), r1: Math.max(x1, x + length) }
}

type Drag = { key: SlotKey; corner: string | null; x: number; y: number; box: Box }

export function FillBoxes({ state, set, pageWidth, imageWidth, imageHeight }: {
  state: FillState
  set: (change: Partial<FillState>) => void
  pageWidth: number
  imageWidth: number
  imageHeight: number
}) {
  const layer = useRef<HTMLDivElement>(null)
  const drag = useRef<Drag | null>(null)
  const [moving, setMoving] = useState<{ key: SlotKey; box: Box } | null>(null)
  const pageHeight = (pageWidth * imageHeight) / imageWidth
  // cỡ chữ theo pt quy ra pixel: ảnh trang vẽ ở 150 dpi, trang đang hiện rộng pageWidth pixel
  const pxPerPt = pageWidth / ((imageWidth * 72) / 150)
  const values = fillValues(state)

  function down(event: ReactPointerEvent, key: SlotKey, corner: string | null, box: Box) {
    if (state.busy) return
    event.preventDefault()
    ;(event.target as HTMLElement).setPointerCapture(event.pointerId)
    drag.current = { key, corner, x: event.clientX, y: event.clientY, box }
  }

  function move(event: ReactPointerEvent) {
    const d = drag.current
    if (!d) return
    const dx = ((event.clientX - d.x) / pageWidth) * 100
    const dy = ((event.clientY - d.y) / pageHeight) * 100
    let [a, b, c, e] = d.box
    if (!d.corner) { a += dx; c += dx; b += dy; e += dy } else {
      if (d.corner.includes('w')) a = Math.min(a + dx, c - 1)
      if (d.corner.includes('e')) c = Math.max(c + dx, a + 1)
      if (d.corner.includes('n')) b = Math.min(b + dy, e - 0.5)
      if (d.corner.includes('s')) e = Math.max(e + dy, b + 0.5)
    }
    const r = (n: number) => Math.round(Math.min(100, Math.max(0, n)) * 100) / 100
    setMoving({ key: d.key, box: [r(a), r(b), r(c), r(e)] })
  }

  function up() {
    if (drag.current && moving) set({ boxes: { ...state.boxes, [moving.key]: moving.box } })
    drag.current = null
    setMoving(null)
  }

  const boxes: ReactNode[] = []
  for (const item of [state.info.number, state.info.date]) {
    for (const [key, slot] of Object.entries(item.slots) as [SlotKey, FillSlot][]) {
      // chỗ đã có chữ mà chưa bấm Đổi thì để yên, không vẽ gì
      if (slot.filled && !values.edit.includes(key)) continue
      const shift = moving?.key === key ? moving.box : null
      const box: Box = shift ?? slot.box
      const baseline = shift ? slot.baseline + shift[1] - slot.box[1] : slot.baseline
      const top = (box[1] / 100) * pageHeight
      const height = ((box[3] - box[1]) / 100) * pageHeight
      let left = (box[0] / 100) * pageWidth
      let width = ((box[2] - box[0]) / 100) * pageWidth
      let text: ReactNode = null
      if (slot.text) {
        const l = layoutPx({ ...slot, box }, item.font, slot.text, pageWidth, pxPerPt, item.line)
        left = l.r0
        width = l.r1 - l.r0
        // dòng chữ cao 1 cỡ chữ, đỉnh cách đường chân chữ 0,8375 cỡ chữ (ascent của Tinos): chữ ghi nằm cùng dòng chữ in
        text = (
          <span className="fill-text" style={{
            left: l.x - l.r0, top: (baseline / 100) * pageHeight - 0.8375 * l.size - top, fontSize: l.size,
            fontStyle: item.font.italic ? 'italic' : 'normal', fontWeight: item.font.bold ? 700 : 400, color: item.font.color,
          }}>{slot.text}</span>
        )
      }
      boxes.push(
        <div key={key} className={cx('fill-box', item.line ? 'fill-box-line' : slot.filled ? 'fill-box-cover' : 'fill-box-mark', moving?.key === key && 'fill-box-active')}
          style={{ left, top, width, height }} onPointerDown={(event) => down(event, key, null, box)}>
          {text}
          <span className="fill-tag">{TAGS[key]}</span>
          {['nw', 'ne', 'sw', 'se'].map((corner) => (
            <span key={corner} className={`fill-handle fill-handle-${corner}`}
              onPointerDown={(event) => { event.stopPropagation(); down(event, key, corner, box) }} />
          ))}
        </div>,
      )
    }
  }
  return <div ref={layer} className="absolute inset-0" onPointerMove={move} onPointerUp={up} onPointerCancel={up}>{boxes}</div>
}
