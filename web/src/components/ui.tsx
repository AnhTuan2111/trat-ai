// Component dùng chung, cùng tên với component trong file Figma Trat-AI (trang Components): Button, Button sm, Icon
// button, Tab, Filter chip, Search input, Text input. Màu đi qua token trong tokens.css, bóng theo ba tầng shadow-e1/2/3
// (issue #37). Sửa một bên thì sửa cả bên kia.
import { LoaderCircle, Search } from 'lucide-react'
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from 'react'

export function cx(...names: (string | false | null | undefined)[]) {
  return names.filter(Boolean).join(' ')
}

type Variant = 'primary' | 'outline' | 'danger' | 'ghost'

// Figma "Button" và "Button sm": Primary nền đỏ, Outline viền xám, Danger viền đỏ chữ đỏ (việc không hoàn tác được)
const LOOK: Record<Variant, string> = {
  primary: 'border-primary bg-primary text-primary-foreground hover:bg-primary/90 font-semibold',
  outline: 'border-input bg-background text-foreground hover:bg-muted font-medium',
  danger: 'border-primary bg-background text-primary hover:bg-danger-soft font-medium',
  ghost: 'border-transparent text-foreground hover:bg-muted font-medium',
}

export function buttonClass(variant: Variant = 'outline', size: 'md' | 'sm' = 'md', className?: string) {
  return cx(
    'press inline-flex items-center justify-center gap-1.5 rounded-lg border whitespace-nowrap no-underline',
    size === 'md' ? 'h-9 px-3.5 text-sm' : 'h-8 px-3 text-[13px]',
    'disabled:cursor-not-allowed disabled:opacity-45 aria-disabled:pointer-events-none aria-disabled:opacity-45',
    'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary',
    LOOK[variant],
    className,
  )
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'md' | 'sm'; busy?: boolean }

export function Button({ variant = 'outline', size = 'md', busy, className, children, disabled, ...props }: ButtonProps) {
  return (
    <button type="button" {...props} disabled={disabled || busy} aria-busy={busy || undefined} className={buttonClass(variant, size, className)}>
      {busy && <LoaderCircle className="spin size-4" aria-hidden />}
      {children}
    </button>
  )
}

// Figma "Icon button": vuông 32, icon 16; tone dark dùng trên nền đen (thanh trên)
export function IconButton({ label, tone = 'light', className, children, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; tone?: 'light' | 'dark' }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...props}
      className={cx(
        'press grid size-8 shrink-0 place-items-center rounded-lg disabled:cursor-not-allowed disabled:opacity-40',
        tone === 'dark' ? 'text-inverse-muted hover:bg-inverse-raised hover:text-inverse-foreground' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
        className,
      )}
    >
      {children}
    </button>
  )
}

// Figma "Tab": chữ xám, tab đang chọn chữ đen có gạch đỏ 2px ở dưới
export function Tabs<T extends string>({ items, value, onChange, label, className }: {
  items: { id: T; name: ReactNode }[]
  value: T
  onChange: (id: T) => void
  label: string
  className?: string
}) {
  return (
    <div role="tablist" aria-label={label} className={cx('flex items-end gap-5', className)}>
      {items.map((item) => (
        <button
          key={item.id}
          role="tab"
          type="button"
          aria-selected={value === item.id}
          onClick={() => onChange(item.id)}
          className={cx(
            'h-10 border-b-2 px-0.5 text-sm font-medium whitespace-nowrap transition-colors duration-(--dur-micro)',
            'focus-visible:outline-2 focus-visible:outline-primary',
            value === item.id ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground',
          )}
        >
          {item.name}
        </button>
      ))}
    </div>
  )
}

// Figma "Filter chip": viên thuốc cao 28; đang chọn thì nền đen chữ trắng
export function FilterChip({ label, count, active, onClick, mono }: { label: ReactNode; count?: ReactNode; active: boolean; onClick: () => void; mono?: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cx(
        'press inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[13px] font-medium whitespace-nowrap',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary',
        active ? 'border-inverse bg-inverse text-inverse-foreground' : 'border-input bg-background text-foreground hover:bg-muted',
        mono && 'measured',
      )}
    >
      {label}
      {count !== undefined && <span className={cx('measured text-xs font-normal', active ? 'text-inverse-muted' : 'text-muted-foreground')}>{count}</span>}
    </button>
  )
}

// Figma "Search input": ô nhập cao 34 có icon kính lúp
export function SearchInput({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className={cx('relative block', className)}>
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <input type="search" {...props} className="input h-[34px] pl-8 text-[13px]" />
    </label>
  )
}

// khối trắng nổi tầng 1 trên nền xám, bo 16, không viền
export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cx('min-w-0 rounded-card bg-background shadow-e1', className)}>{children}</section>
}

// nhãn viên thuốc nền đỏ: bản đang chạy, độ tin cậy thấp
export function Badge({ children, className, mono }: { children: ReactNode; className?: string; mono?: boolean }) {
  return (
    <span className={cx('inline-flex items-center rounded-full bg-primary px-2 py-0.5 text-xs font-medium whitespace-nowrap text-primary-foreground', mono && 'measured rounded-[4px] px-1.5 font-bold', className)}>
      {children}
    </span>
  )
}

// trống: chỗ này chứa gì và việc làm để có nó
export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2 px-5 py-8">
      <p className="font-medium text-foreground">{title}</p>
      {children && <p className="max-w-[60ch] text-muted-foreground">{children}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 px-5 py-6">
      <p className="text-primary">Không tải được: {message}</p>
      {onRetry && <Button onClick={onRetry}>Tải lại</Button>}
    </div>
  )
}

export function SkeletonRows({ rows = 4, columns = 3 }: { rows?: number; columns?: number }) {
  return (
    <div className="space-y-3 px-5 py-5" aria-label="Đang tải">
      {Array.from({ length: rows }, (_, row) => (
        <div key={row} className="grid gap-4" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
          {Array.from({ length: columns }, (_, column) => <span key={column} className="skeleton h-4" />)}
        </div>
      ))}
    </div>
  )
}

export function Spinner({ className }: { className?: string }) {
  return <LoaderCircle className={cx('spin size-4', className)} aria-hidden />
}

export function Field({ label, children, className }: { label: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={cx('block', className)}>
      <span className="mb-1.5 block text-[13px] font-medium text-foreground">{label}</span>
      {children}
    </label>
  )
}

// số kiểu Việt Nam: dấu phẩy thập phân
export const decimal = (n: number, digits = 1) => n.toFixed(digits).replace('.', ',')
export const seconds = (ms: number) => `${decimal(ms / 1000)} giây`
export const percent = (value: number) => `${Math.round(value * 100)}%`
