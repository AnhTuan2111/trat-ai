// Các khối giao diện dùng chung theo bộ component trong file Figma Trat (thông số shadcn/ui): tiêu đề trang kèm nút
// đổi theme, card, nút, badge, bảng, ô nhập, trạng thái đang tải và trống.
// Mọi màu đi qua token trong tokens.css (bg-surface, text-son...), không viết mã màu ở đây.
import { LoaderCircle, Moon, Sun } from 'lucide-react'
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { useTheme } from '../theme'
import { useSlidePill } from './useSlidePill'

export function cx(...names: (string | false | null | undefined)[]) {
  return names.filter(Boolean).join(' ')
}

// Nút vuông kiểu Outline: theme sáng mang icon mặt trăng, theme tối mang mặt trời; bấm là đổi theme và đổi icon
export function ThemeToggle() {
  const [theme, setTheme] = useTheme()
  const dark = theme === 'dark'
  return (
    <button
      type="button"
      onClick={() => setTheme(dark ? 'light' : 'dark')}
      aria-label={dark ? 'Chuyển sang theme sáng' : 'Chuyển sang theme tối'}
      title={dark ? 'Theme sáng' : 'Theme tối'}
      className={buttonClass('outline', 'w-9 shrink-0 px-0!')}
    >
      {dark ? <Sun key="sun" className="icon-in size-4" aria-hidden /> : <Moon key="moon" className="icon-in size-4" aria-hidden />}
    </button>
  )
}

export function PageHeader({ title, description, action }: { title: string; description?: ReactNode; action?: ReactNode }) {
  return (
    <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <div className="min-w-0">
        <h1>{title}</h1>
        {description && <p className="mt-1 max-w-[68ch] text-muted">{description}</p>}
      </div>
      <div className="flex items-center gap-2">
        {action}
        <ThemeToggle />
      </div>
    </header>
  )
}

// Tabs kiểu shadcn: nền sunken, tab đang chọn nổi lên nền surface. Dùng chọn tác vụ, lọc theo split
export function Tabs<T extends string>({ items, value, onChange, label }: {
  items: { id: T; name: ReactNode; title?: string }[]
  value: T
  onChange: (id: T) => void
  label: string
}) {
  const { box, pill } = useSlidePill<HTMLDivElement>('[aria-selected="true"]', value)
  return (
    <div ref={box} role="tablist" aria-label={label} className="relative inline-flex rounded-[10px] bg-sunken p-[3px]">
      <span {...pill} className="slide-pill rounded-lg bg-surface shadow-xs" aria-hidden />
      {items.map((item) => (
        <button
          key={item.id}
          role="tab"
          type="button"
          title={item.title}
          aria-selected={value === item.id}
          onClick={() => onChange(item.id)}
          className={cx(
            'press relative h-[30px] rounded-lg px-3 font-medium whitespace-nowrap',
            'focus-visible:outline-2 focus-visible:outline-son',
            value === item.id ? 'text-ink' : 'text-ink-2 hover:text-ink',
          )}
        >
          {item.name}
        </button>
      ))}
    </div>
  )
}

// Card: nền surface, viền line, bo 14, bóng sm
export function Panel({ title, description, action, children, className, bodyClass }: {
  title?: ReactNode
  description?: ReactNode
  action?: ReactNode
  children?: ReactNode
  className?: string
  bodyClass?: string
}) {
  return (
    <section className={cx('min-w-0 overflow-hidden rounded-card border border-line bg-surface shadow-sm', className)}>
      {(title || action) && (
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 pt-4 pb-1">
          <div className="min-w-0">
            {title && <h2 className="text-title">{title}</h2>}
            {description && <p className="mt-1 text-muted">{description}</p>}
          </div>
          {action}
        </div>
      )}
      {children !== undefined && <div className={bodyClass}>{children}</div>}
    </section>
  )
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'outline' | 'ghost' | 'danger'
  busy?: boolean
}

// Default (son), Outline, Ghost như component Button trong Figma; danger là Ghost chữ son, dùng cho nút xoá
const BUTTON_LOOK = {
  primary: 'border-son bg-son text-on-son hover:bg-son/90 active:bg-son/85',
  outline: 'border-field bg-surface text-ink shadow-xs hover:bg-sunken active:bg-sunken',
  ghost: 'border-transparent text-ink-2 hover:bg-sunken hover:text-ink active:bg-sunken',
  danger: 'border-transparent text-son hover:bg-son-soft active:bg-son-soft',
}

// dùng chung cho thẻ button và cho Link trông như nút (không bọc button trong thẻ a)
export function buttonClass(variant: keyof typeof BUTTON_LOOK = 'outline', className?: string) {
  return cx(
    'press inline-flex h-9 items-center justify-center gap-2 rounded-lg border px-4 text-sm font-medium whitespace-nowrap no-underline',
    'disabled:cursor-not-allowed disabled:opacity-45 aria-disabled:pointer-events-none aria-disabled:opacity-45',
    'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-son',
    BUTTON_LOOK[variant],
    className,
  )
}

export function Button({ variant = 'outline', busy, className, children, disabled, ...props }: ButtonProps) {
  return (
    <button {...props} disabled={disabled || busy} aria-busy={busy || undefined} className={buttonClass(variant, className)}>
      {busy && <LoaderCircle className="spin size-4" aria-hidden />}
      {children}
    </button>
  )
}

// Badge bo tròn: người làm (son), thứ model đo ra hay loại dữ liệu (secondary), tốt (ok), lỗi (son), bình thường
export type Tone = 'plain' | 'person' | 'instrument' | 'ok' | 'bad'

export function Chip({ tone = 'plain', children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  const look = {
    plain: 'border-transparent bg-sunken text-ink-2',
    person: 'border-transparent bg-son-soft text-son',
    instrument: 'border-transparent bg-sunken text-ink-2',
    ok: 'border-transparent bg-ok-soft text-ok',
    bad: 'border-transparent bg-son-soft text-son',
  }[tone]
  return (
    <span className={cx('inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap', look, className)}>
      {children}
    </span>
  )
}

export function Table({ head, children, className }: { head: ReactNode[]; children: ReactNode; className?: string }) {
  return (
    <div className="overflow-x-auto p-4">
      <table className={cx('w-full border-collapse text-left', className)}>
        <thead>
          <tr>
            {head.map((cell, index) => (
              <th key={index} scope="col" className="h-10 bg-sunken px-2 align-middle text-xs font-medium text-muted first:rounded-l-lg first:pl-4 last:rounded-r-lg last:pr-4">
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
    </div>
  )
}

export function Td({ children, className, colSpan }: { children?: ReactNode; className?: string; colSpan?: number }) {
  return <td colSpan={colSpan} className={cx('px-2 py-2.5 align-middle first:pl-4 last:pr-4', className)}>{children}</td>
}

// Trống: nói chỗ này chứa gì và việc làm để có nó
export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2 px-5 py-8">
      <p className="font-medium text-ink">{title}</p>
      {children && <p className="max-w-[60ch] text-muted">{children}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 px-5 py-6">
      <p className="text-son">Không tải được: {message}</p>
      {onRetry && <Button variant="outline" onClick={onRetry}>Tải lại</Button>}
    </div>
  )
}

// Hình chờ theo dáng của bảng sắp hiện
export function SkeletonRows({ rows = 4, columns = 4 }: { rows?: number; columns?: number }) {
  return (
    <div className="space-y-3 px-5 py-5" aria-label="Đang tải">
      {Array.from({ length: rows }, (_, row) => (
        <div key={row} className="grid gap-4" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
          {Array.from({ length: columns }, (_, column) => (
            <span key={column} className="skeleton h-4" />
          ))}
        </div>
      ))}
    </div>
  )
}

export function Spinner({ className }: { className?: string }) {
  return <LoaderCircle className={cx('spin size-4', className)} aria-hidden />
}

// group: ô chứa nhiều ô tích (CheckList) thì không bọc trong thẻ label, vì label lồng label làm bấm nhầm ô đầu
export function Field({ label, hint, children, className, group }: {
  label: ReactNode
  hint?: ReactNode
  children: ReactNode
  className?: string
  group?: boolean
}) {
  const Tag = group ? 'div' : 'label'
  return (
    <Tag className={cx('block', className)}>
      <span className="mb-1.5 block text-[13px] font-medium text-ink-2">{label}</span>
      {children}
      {hint && <span className="mt-1.5 block text-xs leading-relaxed text-muted">{hint}</span>}
    </Tag>
  )
}

// Danh sách ô tích như component Checkbox trong Figma: mỗi dòng một ô, tên, số kèm theo màu nhạt; phần mô tả hiện khi
// rê chuột. Dùng chọn nhiều bộ label hay nhiều văn bản; danh sách dài thì cuộn trong khung cao tối đa 16rem.
export function CheckList({ items, value, onChange, empty, label }: {
  items: { id: string; label: ReactNode; note?: ReactNode; detail?: string }[]
  value: string[]
  onChange: (next: string[]) => void
  empty: ReactNode
  label: string
}) {
  if (!items.length) return <p className="py-1.5 text-muted">{empty}</p>
  return (
    <div role="group" aria-label={label} className="max-h-64 overflow-y-auto">
      {items.map((item) => (
        <label key={item.id} title={item.detail} className="flex cursor-pointer items-center gap-2.5 py-1.5 text-ink">
          <input
            type="checkbox"
            className="shrink-0"
            checked={value.includes(item.id)}
            onChange={(event) => onChange(event.target.checked ? [...value, item.id] : value.filter((v) => v !== item.id))}
          />
          <span className="min-w-0 truncate">{item.label}</span>
          {item.note !== undefined && <span className="shrink-0 text-muted">({item.note})</span>}
        </label>
      ))}
    </div>
  )
}
