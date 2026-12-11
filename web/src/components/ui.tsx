// Component dùng chung, cùng tên với component trong file Figma Trat-AI (trang Components): Button, Button sm, Icon
// button, Tab, Filter chip, Search input, Text input. Màu đi qua token trong tokens.css, bóng theo ba tầng shadow-e1/2/3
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

// Figma "Filter chip": viên thuốc cao 28; đang chọn thì nền đen chữ trắng. Nền đen không nằm trên chip mà là lớp nền trượt
// của ChipGroup bên dưới, nên chip chỉ dùng trong ChipGroup.
export function FilterChip({ label, count, active, onClick, mono }: { label: ReactNode; count?: ReactNode; active: boolean; onClick: () => void; mono?: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cx(
        'press relative inline-flex h-7 shrink-0 items-center gap-1.5 rounded-full border px-2.5 text-[13px] font-medium whitespace-nowrap',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary',
        active ? 'border-transparent text-inverse-foreground' : 'border-input text-foreground hover:bg-foreground/5',
        mono && 'measured',
      )}
    >
      {label}
      {count !== undefined && <span className={cx('measured text-xs font-normal transition-colors duration-(--dur-short)', active ? 'text-inverse-muted' : 'text-muted-foreground')}>{count}</span>}
    </button>
  )
}

// Hàng chip có nền đen trượt từ chip cũ sang chip mới; value đổi thì đo lại vị trí
export function ChipGroup({ value, className, children }: { value: string; className?: string; children: ReactNode }) {
  const { box, pill } = useSlidePill<HTMLDivElement>('[aria-pressed="true"]', value, { radius: 14 })
  return (
    <div ref={box} className={cx('relative', className)}>
      <span {...pill} className="slide-pill bg-inverse" />
      {children}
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

// khối trắng nổi tầng 1 trên nền xám, bo 16, không viền
export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cx('min-w-0 rounded-card bg-background shadow-e1', className)}>{children}</section>
}

// Figma "Badge": Pill là viên thuốc viền đỏ chữ đỏ, không nền (bản đang chạy); Mono là số phiên bản nhỏ màu xám đứng
// cạnh tên model, không khung
export function Badge({ children, className, mono }: { children: ReactNode; className?: string; mono?: boolean }) {
  return (
    <span className={cx('inline-flex items-center whitespace-nowrap', mono
      ? 'measured text-[13px] font-medium text-muted-foreground'
      : 'rounded-full border border-primary px-2 text-xs leading-[18px] font-medium text-primary', className)}>
      {children}
    </span>
  )
}

// tên trat-* ở tiêu đề: phông bút lông như chữ câu đối (Figma: phông Comforter Brush). Chữ Trát cạnh con dấu không
// dùng component này mà là TratWordmark, vì gõ bằng phông thì dấu sắc chìm vào nét ngang của chữ T.
export function BrandName({ children, className, as: Tag = 'span', title }: {
  children: ReactNode; className?: string; as?: 'span' | 'h1'; title?: string
}) {
  return <Tag title={title} className={cx('font-brand', className)}>{children}</Tag>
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
