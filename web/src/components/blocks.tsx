// Các khối nội dung, khớp một-một với component cùng tên trong file Figma Trat-AI (trang Components, section Content
// blocks): Field row, Code block, Stat, Model card, Release row, Key row, Score row, Key created dialog. Sửa một bên
// thì sửa cả bên kia.
import { Copy } from 'lucide-react'
import { useEffect, useRef, type ReactNode } from 'react'
import { toast } from 'sonner'
import { Badge, Button, cx } from './ui'

const decimal = (n: number, digits = 2) => n.toFixed(digits).replace('.', ',')

// Figma "Field row": tên trường, giá trị, độ tin cậy; trường null hiện chữ nhạt ("không tìm thấy", hay "chưa làm" với
// trường Trát chưa làm)
// confidence: null là model trả độ tin cậy null; bỏ trống (undefined) là trường không có độ tin cậy riêng, cột để trống
export function FieldRow({ name, value, confidence, empty = 'không tìm thấy' }: { name: string; value: ReactNode | null; confidence?: number | null; empty?: string }) {
  return (
    <div className="flex items-start gap-3 border-b border-line px-3 py-2.5">
      <span className="w-28 shrink-0 text-[13px] text-muted">{name}</span>
      <span className={cx('min-w-0 flex-1 break-words', value === null ? 'text-muted' : 'font-medium text-ink')}>{value ?? empty}</span>
      <span className="measured w-10 shrink-0 text-right text-xs text-muted">{confidence === undefined ? '' : confidence === null ? 'null' : decimal(confidence)}</span>
    </div>
  )
}

// Figma "Code block": nền code, chữ on-code (tối ở cả hai theme); copy thì có nút chép
export function CodeBlock({ children, copy }: { children: string; copy?: string }) {
  return (
    <div className="relative rounded-lg bg-code">
      <pre className="measured m-0 overflow-x-auto px-4 py-3.5 text-xs leading-[19px] whitespace-pre-wrap text-on-code">{children}</pre>
      {copy !== undefined && (
        <button
          type="button"
          onClick={() => navigator.clipboard.writeText(copy).then(() => toast.success('Đã chép'))}
          className="press absolute top-2 right-2 grid size-8 place-items-center rounded-md text-side-muted hover:bg-side-active hover:text-side-ink focus-visible:outline-2 focus-visible:outline-son"
          aria-label="Chép"
        >
          <Copy className="size-4" aria-hidden />
        </button>
      )}
    </div>
  )
}

// Figma "Stat": nhãn, số to, một dòng ghi chú
export function Stat({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="min-w-0 rounded-[10px] border border-line bg-surface px-4 py-3.5">
      <p className="text-[13px] text-muted">{label}</p>
      <p className="mt-1 text-2xl leading-8 font-semibold text-ink">{value}</p>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </div>
  )
}

// Figma "Model card" (State=Default, Selected): tên model mono, phiên bản, mô tả, thời gian trả lời
export function ModelCard({ name, version, description, meta, selected, onClick }: {
  name: string
  version: string | null
  description: string
  meta: string
  selected: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      className={cx(
        'press flex w-full flex-col gap-1.5 rounded-[10px] border px-4 py-3.5 text-left',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-son',
        selected ? 'border-[1.5px] border-son bg-son-soft' : 'border-line bg-surface hover:border-field',
      )}
    >
      <span className="flex items-center gap-2">
        <span className="measured flex-1 text-sm font-semibold text-ink">{name}</span>
        {version && <Badge variant={selected ? 'son' : 'secondary'}>{version}</Badge>}
      </span>
      <span className="text-[13px] text-ink-2">{description}</span>
      <span className="measured text-xs text-muted">{meta}</span>
    </button>
  )
}

// Figma "Release row": phiên bản, ngày, ghi chú, điểm, dấu đang chạy. head là hàng tiêu đề nền sunken
export function ReleaseRow({ version, date, notes, score, running, head }: {
  version: ReactNode
  date: ReactNode
  notes: ReactNode
  score: ReactNode
  running?: boolean
  head?: boolean
}) {
  return (
    <div className={cx('flex items-center gap-4 border-b border-line px-3 py-3', head && 'bg-sunken text-xs font-medium text-muted')}>
      <span className={cx('w-14 shrink-0', !head && 'measured font-semibold text-ink')}>{version}</span>
      <span className={cx('w-24 shrink-0', !head && 'measured text-ink-2')}>{date}</span>
      <span className={cx('min-w-0 flex-1', !head && 'text-ink')}>{notes}</span>
      <span className={cx('w-40 shrink-0', !head && 'measured text-xs text-ink-2')}>{score}</span>
      <span className="flex w-24 shrink-0 justify-end">{running && <Badge variant="son">Đang chạy</Badge>}</span>
    </div>
  )
}

// Figma "Key row": tên, key rút gọn, ngày tạo, lần gọi gần nhất, số lần gọi, nút Thu hồi (Button Danger)
export function KeyRow({ name, keyText, created, lastUsed, calls, onRevoke, head }: {
  name: ReactNode
  keyText: ReactNode
  created: ReactNode
  lastUsed: ReactNode
  calls: ReactNode
  onRevoke?: () => void
  head?: boolean
}) {
  return (
    <div className={cx('flex items-center gap-4 border-b border-line px-3 py-2', head ? 'bg-sunken py-3 text-xs font-medium text-muted' : 'min-h-[52px]')}>
      <span className={cx('min-w-0 flex-1 truncate', !head && 'font-medium text-ink')}>{name}</span>
      <span className={cx('w-40 shrink-0 truncate', !head && 'measured text-ink-2')}>{keyText}</span>
      <span className={cx('w-24 shrink-0', !head && 'measured text-ink-2')}>{created}</span>
      <span className={cx('w-32 shrink-0', !head && 'measured text-ink-2')}>{lastUsed}</span>
      <span className={cx('w-20 shrink-0 text-right', !head && 'measured font-medium text-ink')}>{calls}</span>
      <span className="flex w-24 shrink-0 justify-end">{onRevoke && <Button variant="danger" onClick={onRevoke}>Thu hồi</Button>}</span>
    </div>
  )
}

// Figma "Score row": tên trường, điểm bản trước, điểm bản đang chạy (tăng từ 5 điểm thì màu ok), số đúng trên tổng
export function ScoreRow({ field, before, after, raw, head }: {
  field: ReactNode
  before: ReactNode
  after: ReactNode
  raw: ReactNode
  head?: boolean | 'up'
}) {
  const isHead = head === true
  return (
    <div className={cx('flex items-center gap-4 border-b border-line px-3 py-3', isHead && 'bg-sunken text-xs font-medium text-muted')}>
      <span className={cx('min-w-0 flex-1', !isHead && 'text-ink')}>{field}</span>
      <span className={cx('w-28 shrink-0 text-right', !isHead && 'measured text-ink-2')}>{before}</span>
      <span className={cx('w-28 shrink-0 text-right', !isHead && 'measured font-semibold', head === 'up' ? 'text-ok' : !isHead && 'text-ink')}>{after}</span>
      <span className={cx('w-24 shrink-0 text-right', !isHead && 'measured text-xs text-muted')}>{raw}</span>
    </div>
  )
}

// Figma "Key created dialog": hiện key đầy đủ một lần, chép rồi đóng
export function KeyCreatedDialog({ name, value, onClose }: { name: string; value: string; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    dialog.current?.showModal()
  }, [])
  return (
    <dialog
      ref={dialog}
      onCancel={(event) => event.preventDefault()}
      className="ask m-auto w-[min(30rem,calc(100vw-2rem))] rounded-card border border-line bg-surface p-0 text-ink shadow-sm"
    >
      <div className="flex flex-col gap-3.5 p-6">
        <h2 className="text-lg">Key mới: {name}</h2>
        <p className="text-ink-2">Chép key này ngay. Trát chỉ lưu bản băm, đóng hộp này là không xem lại được nữa.</p>
        <CodeBlock>{value}</CodeBlock>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>Đã chép, đóng</Button>
          <Button variant="primary" onClick={() => navigator.clipboard.writeText(value).then(() => toast.success('Đã chép key'))}>Chép key</Button>
        </div>
      </div>
    </dialog>
  )
}
