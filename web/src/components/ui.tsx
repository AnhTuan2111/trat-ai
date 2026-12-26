// Component dùng chung, cùng tên với component trong file Figma Trat-AI (trang Components): Button, Button sm, Icon
// button, Tab, Search input, Text input; các khối của khung mới nằm ở kit.tsx. Màu đi qua token trong tokens.css, bóng theo ba tầng shadow-e1/2/3
// (issue #37). Sửa một bên thì sửa cả bên kia.
import { LoaderCircle, Search } from 'lucide-react'
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from 'react'
import { useSlidePill } from './useSlidePill'

export function cx(...names: (string | false | null | undefined)[]) {
  return names.filter(Boolean).join(' ')
}

type Variant = 'primary' | 'outline' | 'danger' | 'ghost'

// Figma "Button" và "Button sm": Primary nền đỏ, Outline viền xám, Danger viền đỏ chữ đỏ (việc không hoàn tác được).
// Không dùng nền đỏ nhạt kèm chữ đỏ ở nút hay nhãn, kể cả lúc rê chuột.
const LOOK: Record<Variant, string> = {
  primary: 'border-primary bg-primary text-primary-foreground hover:bg-primary/90 font-semibold',
  outline: 'border-input bg-background text-foreground hover:bg-muted font-medium',
  danger: 'border-primary bg-background text-primary hover:bg-muted font-medium',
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

// Figma "Icon button": vuông 32, icon 16; tone dark dùng trên thanh trên
export function IconButton({ label, tone = 'light', className, children, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; tone?: 'light' | 'dark' }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...props}
      className={cx(
        'press grid size-8 shrink-0 place-items-center rounded-lg disabled:cursor-not-allowed disabled:opacity-40',
        tone === 'dark' ? 'text-bar-muted hover:bg-bar-hover hover:text-bar-foreground' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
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
  // gạch đỏ dưới tab đang chọn, kèm vệt đỏ mờ dần lên trên, trượt sang tab mới.
  // Lưới co theo nội dung có các cột 1fr nên mọi tab rộng bằng tab có chữ dài nhất (issue #45)
  const { box, pill } = useSlidePill<HTMLDivElement>('[aria-selected="true"]', value)
  return (
    <div className={className}>
      <div ref={box} role="tablist" aria-label={label} className="relative inline-grid auto-cols-fr grid-flow-col items-end">
        <span {...pill} className="slide-pill tab-glow" />
        {items.map((item) => (
          <button
            key={item.id}
            role="tab"
            type="button"
            aria-selected={value === item.id}
            onClick={() => onChange(item.id)}
            className={cx(
              'relative h-10 px-4 text-center text-sm font-medium whitespace-nowrap transition-colors duration-(--dur-short)',
              'focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary',
              value === item.id ? 'text-foreground' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {item.name}
          </button>
        ))}
      </div>
    </div>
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
