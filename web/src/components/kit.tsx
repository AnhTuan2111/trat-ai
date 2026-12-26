// Component của khung mới (Chạy thử, Model, API key, Docs), cùng tên với component trong file Figma Trat-AI: Segment, View switch, Panel head,
// Field row, Check row, List row, Option card, Setting row, Select, Menu, Table cell, Document card, Stat. Nút, ô nhập, nhãn nằm ở ui.tsx.
import { Check, ChevronDown, ChevronRight, Minus, Plus, X } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type TextareaHTMLAttributes } from 'react'
import { createPortal } from 'react-dom'
import { pct, vnDate } from '../lib'
import { cx, IconButton } from './ui'

const FOCUS = 'focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary'
// dưới mức này thì điểm in đỏ, để người dùng xem lại
export const REVIEW = 0.7

export function Title({ children, className }: { children: ReactNode; className?: string }) {
  return <h1 className={cx('text-[28px] leading-9', className)}>{children}</h1>
}

export function Muted({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cx('text-[13px] text-muted-foreground', className)}>{children}</span>
}

// ---------- lớp nổi neo vào một nút: đóng khi bấm ra ngoài hay bấm Esc, tự lật lên trên khi hết chỗ ----------

export function Popover({ trigger, children, width, align = 'left', className, label }: {
  trigger: (open: boolean, toggle: () => void) => ReactNode
  children: (close: () => void) => ReactNode
  width?: number | 'trigger'
  align?: 'left' | 'right'
  className?: string
  label: string
}) {
  const [open, setOpen] = useState(false)
  // trong hộp thoại thì lớp nổi phải nằm trong thẻ <dialog>, vì hộp thoại mở bằng showModal đè lên mọi thứ khác của trang
  const [host, setHost] = useState<Element | null>(null)
  const anchor = useRef<HTMLSpanElement>(null)
  const layer = useRef<HTMLDivElement>(null)
  const [place, setPlace] = useState<CSSProperties>({ visibility: 'hidden' })

  useLayoutEffect(() => {
    if (!open) return
    const put = () => {
      const a = (anchor.current?.firstElementChild ?? anchor.current)?.getBoundingClientRect()
      const l = layer.current
      if (!a || !l) return
      const w = width === 'trigger' ? a.width : width ?? l.offsetWidth
      const below = window.innerHeight - a.bottom - 14
      const up = below < Math.min(l.scrollHeight, 320) && a.top > below
      const left = Math.min(Math.max(8, align === 'right' ? a.right - w : a.left), Math.max(8, window.innerWidth - w - 8))
      setPlace({ left, width: width ? w : undefined, maxHeight: Math.max(160, up ? a.top - 14 : below), ...(up ? { bottom: window.innerHeight - a.top + 6 } : { top: a.bottom + 6 }) })
    }
    put()
    const outside = (event: PointerEvent) => {
      const target = event.target as Node
      if (!layer.current?.contains(target) && !anchor.current?.contains(target)) setOpen(false)
    }
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') { event.stopPropagation(); setOpen(false) } }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    window.addEventListener('resize', put)
    window.addEventListener('scroll', put, true)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
      window.removeEventListener('resize', put)
      window.removeEventListener('scroll', put, true)
    }
  }, [open, width, align])

  function toggle() {
    setHost(anchor.current?.closest('dialog') ?? document.body)
    setOpen(!open)
  }
  return (
    <>
      <span ref={anchor} className="contents">{trigger(open, toggle)}</span>
      {open && host && createPortal(
        <div ref={layer} role="dialog" aria-label={label} style={place}
          className={cx('tip-in fixed z-(--z-toast) overflow-y-auto rounded-xl bg-background p-1.5 text-foreground shadow-e3', className)}>
          {children(() => setOpen(false))}
        </div>, host)}
    </>
  )
}

export type Option<T extends string> = { id: T; name: string; meta?: string }

// ô chọn: bảng chọn tự vẽ, không dùng <select> của trình duyệt vì không đổi được kiểu
export function Select<T extends string>({ value, options, onChange, label, className, size = 'md' }: {
  value: T; options: Option<T>[]; onChange: (id: T) => void; label: string; className?: string; size?: 'md' | 'sm'
}) {
  const now = options.find((o) => o.id === value)
  return (
    <Popover label={label} width={undefined} trigger={(open, toggle) => (
      <button type="button" aria-label={label} aria-haspopup="listbox" aria-expanded={open} onClick={toggle}
        className={cx('press inline-flex min-w-0 items-center gap-2 rounded-lg border bg-background pr-2.5 pl-3 text-left', open ? 'border-primary' : 'border-input hover:bg-muted',
          size === 'md' ? 'h-9 text-sm' : 'h-8 text-[13px]', FOCUS, className)}>
        <span className="min-w-0 flex-1 truncate font-medium">{now?.name ?? value}</span>
        <ChevronDown className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      </button>
    )}>
      {(close) => (
        <div role="listbox" aria-label={label} className="min-w-44">
          {options.map((o) => (
            <button key={o.id} type="button" role="option" aria-selected={o.id === value} onClick={() => { onChange(o.id); close() }}
              className={cx('flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-[13px] hover:bg-muted', FOCUS)}>
              <span className="w-4 shrink-0">{o.id === value && <Check className="size-4 text-primary" aria-hidden />}</span>
              <span className={cx('flex-1', o.id === value && 'font-semibold')}>{o.name}</span>
              {o.meta && <span className="text-xs text-muted-foreground">{o.meta}</span>}
            </button>
          ))}
        </div>
      )}
    </Popover>
  )
}

export function MenuItem({ icon, children, danger, onClick }: { icon: ReactNode; children: ReactNode; danger?: boolean; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className={cx('flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-[13px] hover:bg-muted [&_svg]:size-4', danger && 'text-primary', FOCUS)}>
      {icon}{children}
    </button>
  )
}

// ---------- công tắc và ô chọn ----------

export function Segment<T extends string>({ items, value, onChange, label, className, fill }: {
  items: { id: T; name: string }[]; value: T; onChange: (id: T) => void; label: string; className?: string; fill?: boolean
}) {
  return (
    <div role="radiogroup" aria-label={label} className={cx('grid auto-cols-fr grid-flow-col gap-0.5 rounded-lg bg-muted p-[3px]', fill ? 'w-full' : 'w-max', className)}>
      {items.map((item) => (
        <button key={item.id} type="button" role="radio" aria-checked={item.id === value} onClick={() => onChange(item.id)}
          className={cx('press h-7 rounded-md px-3 text-[13px] whitespace-nowrap', FOCUS, item.id === value ? 'bg-background font-semibold shadow-e1' : 'text-muted-foreground hover:text-foreground')}>
          {item.name}
        </button>
      ))}
    </div>
  )
}

export function Toggle({ on, onChange, label, disabled }: { on: boolean; onChange: (on: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)}
      className={cx('press relative h-5 w-9 shrink-0 rounded-full disabled:opacity-45', on ? 'bg-primary' : 'bg-input', 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary')}>
      <span className="absolute top-0.5 left-0.5 size-4 rounded-full bg-background transition-transform duration-(--dur-short) ease-(--ease-ios)" style={{ transform: on ? 'translateX(16px)' : undefined }} />
    </button>
  )
}

export function CheckBox({ on, className }: { on: boolean; className?: string }) {
  return (
    <span className={cx('grid size-[18px] shrink-0 place-items-center rounded', on ? 'bg-primary text-primary-foreground' : 'border border-input bg-background', className)}>
      {on && <Check className="size-3" strokeWidth={3} aria-hidden />}
    </span>
  )
}

// chip chọn nhiều: danh sách model của một key, giá trị của một tiêu chí
export function Chip({ on, children, onClick, onRemove }: { on?: boolean; children: ReactNode; onClick?: () => void; onRemove?: () => void }) {
  const look = cx('inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[13px] font-medium', on ? 'border-inverse bg-inverse text-inverse-foreground' : 'border-input')
  if (onRemove) {
    return (
      <span className={cx(look, 'pr-1')}>
        {children}
        <button type="button" aria-label="Bỏ" onClick={onRemove} className={cx('press grid size-5 place-items-center rounded-full text-muted-foreground hover:bg-muted hover:text-foreground', FOCUS)}><X className="size-3" aria-hidden /></button>
      </span>
    )
  }
  return <button type="button" aria-pressed={on} onClick={onClick} className={cx('press hover:bg-foreground/5', look, on && 'hover:bg-inverse', FOCUS)}>{children}</button>
}

export function Affix({ value, onChange, suffix, prefix, placeholder, label, className, numeric, disabled }: {
  value: string; onChange: (value: string) => void; suffix?: string; prefix?: string; placeholder?: string; label: string; className?: string; numeric?: boolean; disabled?: boolean
}) {
  return (
    <label className={cx('input flex items-center gap-1.5 focus-within:border-primary', disabled && 'bg-muted', className)}>
      {prefix && <span className="shrink-0 text-sm text-muted-foreground">{prefix}</span>}
      <input aria-label={label} value={value} disabled={disabled} placeholder={placeholder} inputMode={numeric ? 'numeric' : undefined}
        onChange={(event) => onChange(numeric ? event.target.value.replace(/\D/g, '').slice(0, 9) : event.target.value)}
        className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground" />
      {suffix && <span className="shrink-0 text-sm text-muted-foreground">{suffix}</span>}
    </label>
  )
}

// ô chữ nhiều dòng, tự cao theo chữ
export function TextArea({ value, className, min = 2, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement> & { value: string; min?: number }) {
  const box = useRef<HTMLTextAreaElement>(null)
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight + 2}px`
  }, [value])
  return <textarea ref={box} rows={min} value={value} {...props} className={cx('input resize-none py-2 leading-[22px]', className)} style={{ height: 'auto' }} />
}

export function Label({ children, meta, action }: { children: ReactNode; meta?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex min-h-8 items-center gap-2">
      <span className="text-sm font-semibold">{children}</span>
      <span className="flex-1" />
      {meta && <Muted>{meta}</Muted>}
      {action}
    </div>
  )
}

export function Group({ label, meta, action, children, className }: { label: ReactNode; meta?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return <div className={cx('min-w-0', className)}><Label meta={meta} action={action}>{label}</Label><div className="mt-1.5">{children}</div></div>
}

// ---------- khối và dòng ----------

export function Box({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cx('min-w-0 overflow-clip rounded-card bg-background shadow-e1', className)}>{children}</section>
}

// đầu một mục sổ ra được: đóng thì vẫn đọc được tóm tắt ở meta
export function Panel({ title, meta, count, children, defaultOpen = true, open, onToggle, danger, action }: {
  title: ReactNode; meta?: ReactNode; count?: ReactNode; children?: ReactNode; defaultOpen?: boolean; open?: boolean; onToggle?: () => void; danger?: boolean
  // nút hay công tắc đứng cuối đầu mục, nằm ngoài nút sổ ra
  action?: ReactNode
}) {
  const [own, setOwn] = useState(defaultOpen)
  const shown = open ?? own
  return (
    <div>
      <div className="flex items-center border-b border-border hover:bg-card">
      <button type="button" aria-expanded={shown} onClick={onToggle ?? (() => setOwn(!own))}
        className={cx('flex min-w-0 flex-1 items-center gap-2.5 px-5 py-3.5 text-left', FOCUS)}>
        {shown ? <ChevronDown className="size-4 shrink-0" aria-hidden /> : <ChevronRight className="size-4 shrink-0" aria-hidden />}
        <span className="shrink-0 text-[15px] font-semibold">{title}</span>
        <span className="min-w-0 flex-1 truncate text-[13px] text-muted-foreground">{meta}</span>
        {count !== undefined && <span className={cx('measured shrink-0 text-[13px]', danger ? 'font-semibold text-primary' : 'text-muted-foreground')}>{count}</span>}
      </button>
      {action && <span className="flex shrink-0 pr-5">{action}</span>}
      </div>
      {shown && children}
    </div>
  )
}

export function Score({ value }: { value: number | null | undefined }) {
  if (value === null || value === undefined) return null
  return <span title={value < REVIEW ? 'Chưa chắc, nên xem lại' : undefined} className={cx('measured shrink-0 text-xs leading-[22px]', value < REVIEW ? 'font-semibold text-primary' : 'text-muted-foreground')}>{pct(value)}</span>
}

// một trường và giá trị: rê chuột thì chỗ tương ứng trên trang sáng lên, bấm thì sổ phần đối chiếu (children)
export function FieldRow({ label, value, missing = 'không tìm thấy', score, active, open, onHover, onClick, children, narrow, verdict }: {
  label: ReactNode; value: ReactNode; missing?: string; score?: number | null; active?: boolean; open?: boolean
  onHover?: (on: boolean) => void; onClick?: () => void; children?: ReactNode; narrow?: boolean; verdict?: 'ok' | 'wrong'
}) {
  const empty = value === null || value === undefined || value === ''
  const Tag = onClick ? 'button' : 'div'
  const row = useRef<HTMLElement>(null)
  // vùng trên trang đang được rê chuột thì kéo dòng tương ứng vào tầm nhìn
  useEffect(() => { if (active && row.current && !row.current.matches(':hover')) row.current.scrollIntoView({ block: 'nearest' }) }, [active])
  return (
    <div className="border-b border-border">
      <Tag ref={row as never} {...(onClick ? { type: 'button' as const, onClick, 'aria-expanded': open } : {})} onPointerEnter={() => onHover?.(true)} onPointerLeave={() => onHover?.(false)}
        className={cx('flex w-full items-start gap-4 py-[11px] pr-5 text-left', narrow ? 'pl-5' : 'pl-[46px]', (active || open) && 'bg-card', onClick && cx('hover:bg-card', FOCUS))}>
        <span className={cx('shrink-0 text-[13px] leading-[22px] text-muted-foreground', narrow ? 'w-9' : 'w-[134px]')}>{label}</span>
        <span className={cx('min-w-0 flex-1 text-[15px] leading-[22px] [overflow-wrap:anywhere]', empty ? 'text-muted-foreground' : 'font-medium')}>{empty ? missing : value}</span>
        {verdict && <span className={cx('text-xs leading-[22px]', verdict === 'ok' ? 'text-muted-foreground' : 'font-semibold text-primary')}>{verdict === 'ok' ? 'đã khớp' : 'sai'}</span>}
        <Score value={score} />
      </Tag>
      {open && children && <div className={cx('space-y-3.5 border-t border-border bg-card py-4 pr-5', narrow ? 'pl-5' : 'pl-[46px]')}>{children}</div>}
    </div>
  )
}

export function ListRow({ name, value, current, marked, onClick, sub }: { name: ReactNode; value?: ReactNode; current?: boolean; marked?: boolean; onClick?: () => void; sub?: ReactNode }) {
  const body = (
    <>
      <span className="min-w-0 flex-1">
        <span className={cx('block text-sm leading-[22px]', (current || marked) && 'font-semibold')}>{marked ? <mark className="rounded bg-mark px-1 text-inherit">{name}</mark> : name}</span>
        {sub && <span className="block text-xs text-muted-foreground">{sub}</span>}
      </span>
      {value !== undefined && <span className="shrink-0 text-[13px] text-muted-foreground">{value}</span>}
    </>
  )
  const look = cx('flex w-full items-start gap-4 border-b border-border px-5 py-[11px] text-left last:border-b-0', current && 'bg-muted')
  return onClick ? <button type="button" aria-current={current || undefined} onClick={onClick} className={cx(look, 'hover:bg-card', FOCUS)}>{body}</button> : <div className={look}>{body}</div>
}

export function CheckRow({ on, title, sub, onChange }: { on: boolean; title: ReactNode; sub?: ReactNode; onChange: () => void }) {
  return (
    <button type="button" role="checkbox" aria-checked={on} onClick={onChange} className={cx('flex w-full items-center gap-3.5 border-b border-border px-4 py-2.5 text-left last:border-b-0 hover:bg-card', FOCUS)}>
      <CheckBox on={on} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{title}</span>
        {sub && <span className="block truncate text-xs text-muted-foreground">{sub}</span>}
      </span>
    </button>
  )
}

export function OptionCard({ title, sub, selected, onClick }: { title: ReactNode; sub: ReactNode; selected?: boolean; onClick: () => void }) {
  return (
    <button type="button" aria-pressed={selected} onClick={onClick}
      className={cx('press w-full rounded-xl bg-background px-[18px] py-4 text-left', selected ? 'outline-2 -outline-offset-2 outline-primary' : cx('shadow-e1 hover:shadow-e2', FOCUS))}>
      <span className="flex items-start gap-2 text-[15px] font-semibold"><span className="flex-1">{title}</span>{selected && <Check className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />}</span>
      <span className="mt-1 block text-[13px] text-muted-foreground">{sub}</span>
    </button>
  )
}

export function SettingRow({ title, sub, children }: { title: ReactNode; sub?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-border px-5 py-3.5 last:border-b-0">
      <div className="min-w-[220px] flex-1">
        <p className="text-sm font-semibold">{title}</p>
        {sub && <p className="text-[13px] leading-5 text-muted-foreground">{sub}</p>}
      </div>
      {children}
    </div>
  )
}

export type DocFacts = { symbolNumber?: string | null; docType?: string | null; type?: string | null; abstract: string; issuingOrg?: string | null; org?: string | null; date?: string | null; documentDate?: string | null }

export function DocCard({ doc, className }: { doc: DocFacts; className?: string }) {
  const type = doc.docType ?? doc.type
  const day = vnDate(doc.date ?? doc.documentDate)
  return (
    <Box className={cx('px-4 py-3.5', className)}>
      <div className="measured flex items-baseline gap-3 text-xs"><span className="flex-1 font-medium">{doc.symbolNumber || type || 'Chưa có số'}</span><span className="text-muted-foreground">{day}</span></div>
      <p className="mt-1.5 text-[15px] leading-[22px] font-semibold [overflow-wrap:anywhere]">{doc.abstract || 'Chưa có trích yếu'}</p>
      <p className="mt-2 text-xs text-muted-foreground">{[doc.symbolNumber ? type : null, doc.issuingOrg ?? doc.org].filter(Boolean).join(', ')}</p>
    </Box>
  )
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <Box className="px-5 py-4">
      <p className="text-[13px] text-muted-foreground">{label}</p>
      <p className="text-[28px] leading-9 font-semibold tracking-[-0.02em]">{value}</p>
      <p className="min-h-[18px] text-xs text-muted-foreground">{sub}</p>
    </Box>
  )
}

// bảng: cột nào có right thì canh phải; rộng hơn khối thì cuộn ngang trong khối
export type Column = { name: string; width?: number; right?: boolean }
export function Table({ columns, children, min = 720 }: { columns: Column[]; children: ReactNode; min?: number }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full table-fixed border-collapse text-[13px]" style={{ minWidth: min }}>
        <colgroup>{columns.map((c, i) => <col key={i} style={{ width: c.width }} />)}</colgroup>
        <thead><tr className="border-b border-border">{columns.map((c, i) => <th key={i} scope="col" className={cx('px-3 py-2.5 text-xs font-medium text-muted-foreground first:pl-5 last:pr-5', c.right ? 'text-right' : 'text-left')}>{c.name}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
export function Tr({ children, onClick, on }: { children: ReactNode; onClick?: () => void; on?: boolean }) {
  return (
    <tr onClick={onClick} tabIndex={onClick ? 0 : undefined} onKeyDown={onClick ? (event) => { if (event.key === 'Enter') onClick() } : undefined}
      className={cx('border-b border-border last:border-b-0', on && 'bg-muted', onClick && cx('cursor-pointer hover:bg-card', FOCUS))}>{children}</tr>
  )
}
export function Td({ children, kind, right, title }: { children?: ReactNode; kind?: 'strong' | 'muted' | 'mono' | 'alert'; right?: boolean; title?: string }) {
  return (
    <td title={title} className={cx('truncate px-3 py-2.5 align-middle leading-5 first:pl-5 last:pr-5', right && 'text-right',
      kind === 'strong' && 'font-semibold', kind === 'muted' && 'text-muted-foreground', kind === 'mono' && 'measured', kind === 'alert' && 'font-medium text-primary')}>{children}</td>
  )
}

export function StepItem({ state, name, time }: { state: 'done' | 'running' | 'waiting'; name: string; time?: string }) {
  return (
    <div className="flex items-center gap-3 py-2.5">
      {state === 'done' && <span className="grid size-5 place-items-center rounded-full bg-foreground text-background"><Check className="size-3" strokeWidth={3} aria-hidden /></span>}
      {state === 'running' && <span className="grid size-5 place-items-center rounded-full border-2 border-primary"><span className="skeleton size-2 rounded-full !bg-primary" /></span>}
      {state === 'waiting' && <span className="size-5 rounded-full border-2 border-input" />}
      <span className={cx('flex-1 text-[15px]', state === 'running' && 'font-semibold', state === 'waiting' && 'text-muted-foreground')}>{name}</span>
      <span className="measured text-[13px] text-muted-foreground">{time}</span>
    </div>
  )
}

export function Quote({ children }: { children: ReactNode }) {
  return <p className="border-l-4 border-mark pl-3 text-sm leading-[22px]">{children}</p>
}

// ---------- hộp thoại ----------

export function Modal({ title, children, onClose, width = 480, footer }: { title: ReactNode; children: ReactNode; onClose: () => void; width?: number; footer?: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal() }, [])
  return (
    <dialog ref={dialog} onCancel={(event) => { event.preventDefault(); onClose() }} aria-label={typeof title === 'string' ? title : undefined}
      className="ask m-auto max-h-[calc(100dvh-2rem)] overflow-y-auto rounded-2xl border-0 bg-background p-6 text-foreground shadow-e3" style={{ width: `min(${width}px, calc(100vw - 2rem))` }}>
      <h2 className="text-xl">{title}</h2>
      <div className="mt-4 space-y-4">{children}</div>
      {footer && <div className="mt-5 flex flex-wrap justify-end gap-2">{footer}</div>}
    </dialog>
  )
}

export function Stepper({ page, pages, onChange }: { page: number; pages: number; onChange: (page: number) => void }) {
  return (
    <>
      <IconButton label="Trang trước" disabled={page <= 0} onClick={() => onChange(page - 1)}><ChevronRight className="size-4 rotate-180" aria-hidden /></IconButton>
      <span className="measured min-w-9 text-center text-[13px] font-medium">{page + 1}/{Math.max(pages, 1)}</span>
      <IconButton label="Trang sau" disabled={page >= pages - 1} onClick={() => onChange(page + 1)}><ChevronRight className="size-4" aria-hidden /></IconButton>
    </>
  )
}

export function ZoomButtons({ zoom, onChange }: { zoom: number; onChange: (zoom: number) => void }) {
  return (
    <>
      <IconButton label="Thu nhỏ" disabled={zoom <= 0.5} onClick={() => onChange(Math.max(0.5, zoom - 0.25))}><Minus className="size-4" aria-hidden /></IconButton>
      <button type="button" title="Về vừa khung" onClick={() => onChange(1)} className="press measured min-w-12 rounded-md px-1 text-center text-[13px] hover:bg-muted">{Math.round(zoom * 100)}%</button>
      <IconButton label="Phóng to" disabled={zoom >= 3} onClick={() => onChange(Math.min(3, zoom + 0.25))}><Plus className="size-4" aria-hidden /></IconButton>
    </>
  )
}
