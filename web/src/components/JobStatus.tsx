// Chip trạng thái của công việc nền, thời gian chạy, và tiến độ fine-tune lấy từ nhật ký
import type { Job } from '../api'
import { cx } from './ui'

// Trạng thái theo component Status trong Figma: chấm màu đứng trước chữ, việc đang chạy mang màu son
const STATUS = {
  running: { text: 'Đang chạy', look: 'bg-son-soft text-son', dot: 'bg-son' },
  queued: { text: 'Đang chờ', look: 'border border-line text-ink-2', dot: 'bg-muted' },
  done: { text: 'Xong', look: 'bg-ok-soft text-ok', dot: 'bg-ok' },
  failed: { text: 'Lỗi', look: 'bg-sunken text-ink', dot: 'bg-son' },
  stopped: { text: 'Đã dừng', look: 'border border-line text-ink-2', dot: 'bg-muted' },
} as const

export function JobStatusBadge({ status }: { status: Job['status'] }) {
  const s = STATUS[status]
  return (
    <span className={cx('inline-flex items-center gap-1.5 rounded-full py-[3px] pr-[9px] pl-2 text-xs font-medium whitespace-nowrap', s.look)}>
      <span className={cx('size-1.5 shrink-0 rounded-full', s.dot, status === 'running' && 'animate-pulse')} aria-hidden />
      {s.text}
    </span>
  )
}

export function duration(job: Job) {
  if (!job.started) return ''
  const seconds = Math.round((job.finished ?? Date.now() / 1000) - job.started)
  if (seconds < 60) return `${seconds} giây`
  const minutes = Math.floor(seconds / 60)
  return minutes < 60 ? `${minutes} phút ${seconds % 60} giây` : `${Math.floor(minutes / 60)} giờ ${minutes % 60} phút`
}

export const isActive = (job: Job) => job.status === 'running' || job.status === 'queued'

// thanh tiến độ: vòng đã chạy trên tổng số vòng
export function Progress({ value, total }: { value: number; total: number }) {
  const ratio = total ? Math.min(1, value / total) : 0
  return (
    <span className="flex items-center gap-3">
      <span className="h-1.5 w-full min-w-20 overflow-hidden rounded-full bg-sunken" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={value}>
        <span className="block h-full origin-left rounded-full bg-son transition-transform duration-(--dur-short) ease-out motion-reduce:transition-none" style={{ transform: `scaleX(${ratio})` }} />
      </span>
      <span className="measured shrink-0 text-xs text-muted">{value}/{total}</span>
    </span>
  )
}
