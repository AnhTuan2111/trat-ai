// Khối nội dung dùng ở nhiều trang (issue #37): khối code nền đen có nút chép.
import { Copy } from 'lucide-react'
import { toast } from 'sonner'
import { cx } from './ui'

export function CodeBlock({ children, copy, className }: { children: string; copy?: string; className?: string }) {
  return (
    <div className={cx('relative min-w-0 rounded-[10px] bg-inverse', className)}>
      <pre className={cx('measured m-0 overflow-x-auto py-3.5 pl-4 text-[13px] leading-[22px] whitespace-pre-wrap text-inverse-foreground', copy !== undefined ? 'pr-12' : 'pr-4')}>{children}</pre>
      {copy !== undefined && (
        <button
          type="button"
          onClick={() => navigator.clipboard.writeText(copy).then(() => toast.success('Đã chép'))}
          className="press absolute top-2 right-2 grid size-8 place-items-center rounded-md text-inverse-muted hover:bg-inverse-raised hover:text-inverse-foreground focus-visible:outline-2 focus-visible:outline-primary"
          aria-label="Chép"
          title="Chép"
        >
          <Copy className="size-4" aria-hidden />
        </button>
      )}
    </div>
  )
}
