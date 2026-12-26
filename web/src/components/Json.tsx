// JSON tô khoá đỏ sẫm, giá trị màu chữ thường (Figma: Code head và khối JSON). Hai khung request, response đứng cạnh nhau ở chế độ JSON của trang Chạy thử,
// khung chi tiết một lượt gọi và trang Docs cùng dùng tệp này.
import { Copy } from 'lucide-react'
import { useEffect, useMemo, useRef, type ReactNode } from 'react'
import { toast } from 'sonner'
import { dump } from '../lib'
import { cx, IconButton } from './ui'

export const copyText = (text: string, done = 'Đã chép') => navigator.clipboard.writeText(text).then(() => toast.success(done), () => toast.error('Trình duyệt không cho chép'))

// khoá là chuỗi đứng trước dấu hai chấm; chuỗi rất dài (chữ của cả văn bản) thì cắt khi hiện, nút Chép vẫn lấy đủ
const TOKEN = /"(?:[^"\\]|\\.)*"(?=\s*:)/g
const LONG = 1200

function shorten(value: unknown): unknown {
  if (typeof value === 'string') return value.length > LONG ? `${value.slice(0, LONG)}… (còn ${value.length - LONG} ký tự)` : value
  if (Array.isArray(value)) return value.length > 40 ? [...value.slice(0, 40).map(shorten), `… còn ${value.length - 40} mục`] : value.map(shorten)
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, shorten(v)]))
  return value
}

function painted(line: string): ReactNode {
  const out: ReactNode[] = []
  let at = 0
  for (const match of line.matchAll(TOKEN)) {
    out.push(line.slice(at, match.index), <span key={match.index} className="text-primary">{match[0]}</span>)
    at = match.index + match[0].length
  }
  out.push(line.slice(at))
  return out
}

// hit: khoá đang được rê chuột ở bảng trường (Docs), đoạn ứng với nó được tô vàng và kéo vào tầm nhìn
export function Json({ value, hit, className }: { value: unknown; hit?: string | null; className?: string }) {
  const lines = useMemo(() => (typeof value === 'string' ? value : dump(shorten(value))).split('\n'), [value])
  const [from, to] = useMemo(() => {
    if (!hit) return [-1, -1]
    const start = lines.findIndex((l) => l.trim().startsWith(`"${hit}"`) || l.includes(`{"${hit}"`) || l.includes(`, "${hit}":`))
    if (start < 0) return [-1, -1]
    const pad = lines[start].match(/^ */)![0]
    if (!/[[{]$/.test(lines[start])) return [start, start]
    const end = lines.findIndex((l, i) => i > start && l.startsWith(`${pad}}`) || i > start && l.startsWith(`${pad}]`))
    return [start, end < 0 ? start : end]
  }, [hit, lines])
  const box = useRef<HTMLPreElement>(null)
  // màn hẹp thì hai cột chung một thanh cuộn, tự cuộn sẽ kéo cả trang khỏi con trỏ
  useEffect(() => { if (from >= 0 && window.matchMedia('(min-width: 80rem)').matches) box.current?.children[from]?.scrollIntoView({ block: 'nearest' }) }, [from])
  return (
    <pre ref={box} className={cx('measured m-0 text-[13px] leading-[21px] whitespace-pre-wrap [overflow-wrap:anywhere]', className)}>
      {lines.map((line, i) => <span key={i} className={cx('block', i >= from && i <= to && from >= 0 && 'bg-mark')}>{typeof value === 'string' ? line || ' ' : painted(line)}</span>)}
    </pre>
  )
}

export function CodeCard({ title, meta, copy, children, className }: { title: string; meta?: string; copy: string; children: ReactNode; className?: string }) {
  return (
    <section className={cx('flex min-w-0 flex-col overflow-clip rounded-card bg-background shadow-e1', className)}>
      <header className="flex shrink-0 items-center gap-3 border-b border-border py-2 pr-3 pl-5">
        <h3>{title}</h3>
        <span className="measured min-w-0 flex-1 truncate text-xs text-muted-foreground">{meta}</span>
        <IconButton label={`Chép ${title.toLowerCase()}`} onClick={() => copyText(copy)}><Copy className="size-4" aria-hidden /></IconButton>
      </header>
      <div className="min-h-0 flex-1 overflow-auto">{children}</div>
    </section>
  )
}

export function InnerHead({ children }: { children: ReactNode }) {
  return <p className="border-y border-border bg-card px-5 py-2.5 text-[13px] font-semibold">{children}</p>
}
