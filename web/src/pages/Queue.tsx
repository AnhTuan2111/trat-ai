// Hàng chờ: mọi công việc nền (train, chấm, tạo dữ liệu, đánh giá), mới nhất ở trên. Việc đang chờ hay đang chạy
// dừng được ngay trên dòng của nó. Trang chi tiết có nhật ký cập nhật liên tục và biểu đồ loss nếu là fine-tune.
import { ChevronLeft } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, formatDate, jobKindName, type Job, type JobMetrics } from '../api'
import { duration, isActive, JobStatusBadge, Progress } from '../components/JobStatus'
import { LineChart } from '../components/LineChart'
import { ask } from '../components/Overlay'
import { Button, Empty, ErrorNote, PageHeader, Panel, SkeletonRows, Table, Tabs, Td } from '../components/ui'
import { useLoad } from '../useLoad'

const FILTERS = [
  { id: 'all', name: 'Tất cả' },
  { id: 'active', name: 'Đang chạy' },
  { id: 'finetune', name: 'Train' },
  { id: 'score', name: 'Chấm điểm' },
  { id: 'other', name: 'Khác' },
]

async function stop(job: Job, after: () => void) {
  if (job.status === 'running' && !(await ask({ title: `Dừng ${job.title}?`, body: 'Việc đang chạy dở sẽ mất kết quả.', ok: 'Dừng việc', danger: true }))) return
  try {
    await api.stopJob(job.id)
    toast.success('Đã dừng')
    after()
  } catch (error) {
    toast.error((error as Error).message)
  }
}

export function QueuePage() {
  const { data, error, reload } = useLoad(api.jobs, [], 3000)
  const [filter, setFilter] = useState('all')
  const navigate = useNavigate()

  const shown = (data ?? []).filter((job) =>
    filter === 'all' ? true
      : filter === 'active' ? isActive(job)
        : filter === 'other' ? !['finetune', 'score'].includes(job.kind)
          : job.kind === filter,
  )
  const waiting = (data ?? []).filter(isActive)

  return (
    <>
      <PageHeader
        title="Hàng chờ"
        action={
          waiting.length > 1 && (
            <Button variant="danger" onClick={async () => {
              if (!(await ask({ title: `Dừng cả ${waiting.length} việc?`, body: 'Gồm việc đang chờ và việc đang chạy. Việc đang chạy dở sẽ mất kết quả.', ok: 'Dừng hết', danger: true }))) return
              for (const job of waiting) await api.stopJob(job.id).catch(() => undefined)
              reload()
            }}>
              Dừng cả {waiting.length} việc
            </Button>
          )
        }
      />
      <div className="mb-4">
        <Tabs label="Lọc theo loại" items={FILTERS} value={filter} onChange={setFilter} />
      </div>
      <Panel>
        {error && !data ? (
          <ErrorNote message={error} onRetry={reload} />
        ) : !data ? (
          <SkeletonRows rows={6} columns={4} />
        ) : shown.length === 0 ? (
          <Empty title="Không có việc nào" />
        ) : (
          <Table head={['Việc', 'Loại', 'Trạng thái', 'Thời gian', 'Tạo lúc', '']}>
            {shown.map((job) => (
              <tr key={job.id} onClick={() => navigate(`/queue/${job.id}`)} className="cursor-pointer hover:bg-paper">
                <Td className="font-medium text-ink">{job.title}</Td>
                <Td className="whitespace-nowrap text-ink-2">{jobKindName[job.kind] ?? job.kind}</Td>
                <Td><JobStatusBadge status={job.status} /></Td>
                <Td className="measured text-xs whitespace-nowrap text-muted">{duration(job)}</Td>
                <Td className="measured text-xs whitespace-nowrap text-muted">{formatDate(job.created)}</Td>
                <Td className="text-right">
                  {isActive(job) && (
                    <Button variant="ghost" onClick={(event) => { event.stopPropagation(); stop(job, reload) }}>Dừng</Button>
                  )}
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </>
  )
}

export function JobDetailPage() {
  const { id = '' } = useParams()
  const [job, setJob] = useState<Job | null>(null)
  const [log, setLog] = useState('')
  const [metrics, setMetrics] = useState<JobMetrics | null>(null)
  const [error, setError] = useState<string | null>(null)
  const logBox = useRef<HTMLPreElement>(null)

  useEffect(() => {
    let alive = true
    async function load() {
      const current = await api.job(id)
      if (!alive) return
      setJob(current)
      setLog((await api.jobLog(id)).text)
      if (current.kind === 'finetune') setMetrics(await api.jobMetrics(id))
      // còn chạy thì hỏi lại sau 2 giây
      if (alive && isActive(current)) setTimeout(() => load().catch((problem) => setError(problem.message)), 2000)
    }
    load().catch((problem) => setError(problem.message))
    return () => {
      alive = false
    }
  }, [id])

  useEffect(() => {
    logBox.current?.scrollTo({ top: logBox.current.scrollHeight })
  }, [log])

  if (error && !job) return <Panel><ErrorNote message={error} /></Panel>
  if (!job) return <Panel><SkeletonRows rows={5} /></Panel>
  const iters = Number(job.params.iters ?? 0)
  const done = metrics?.train.at(-1)?.[0] ?? 0

  return (
    <>
      <Link to="/queue" className="mb-4 inline-flex items-center gap-1.5 text-ink-2 hover:text-son">
        <ChevronLeft className="size-4" /> Hàng chờ
      </Link>
      <PageHeader
        title={job.title}
        description={
          <>
            {jobKindName[job.kind] ?? job.kind}, tạo lúc <span className="measured text-xs text-ink-2">{formatDate(job.created)}</span>
            {job.started ? <>, chạy {duration(job)}</> : null}
          </>
        }
        action={
          <span className="flex items-center gap-3">
            <JobStatusBadge status={job.status} />
            {isActive(job) && <Button onClick={() => stop(job, () => undefined)}>Dừng</Button>}
          </span>
        }
      />
      {job.kind === 'finetune' && metrics && (
        <>
          {iters > 0 && (
            <Panel className="mb-4" bodyClass="px-4 py-3.5">
              <Progress value={done} total={iters} />
            </Panel>
          )}
          <div className="mb-4 grid gap-4 lg:grid-cols-2">
            <Panel bodyClass="p-4">
              <LineChart
                title="Loss"
                series={[
                  { name: 'train', color: 'var(--color-son)', points: metrics.train },
                  { name: 'val', color: 'var(--color-ink)', points: metrics.valid.map((v) => [v[0], v[1]]), dashed: true },
                ]}
              />
            </Panel>
            <Panel bodyClass="p-4">
              <LineChart
                title="Accuracy trên val"
                series={[
                  { name: 'theo ký tự', color: 'var(--color-son)', points: metrics.valid.map((v) => [v[0], v[3]]) },
                  { name: 'cả dòng', color: 'var(--color-ink)', points: metrics.valid.map((v) => [v[0], v[2]]), dashed: true },
                ]}
              />
            </Panel>
          </div>
        </>
      )}
      {job.kind === 'finetune' && job.status === 'done' && (
        <p className="mb-6">
          <span className="measured text-ink-2">model/vietocr/{String(job.params.name)}.pth</span>{' '}
          <Link to="/models" className="ml-2 text-ink-2 underline decoration-field underline-offset-4 hover:text-son">Xem điểm</Link>
        </p>
      )}
      <Panel title="Nhật ký" bodyClass="p-4">
        <pre ref={logBox} className="measured max-h-[60vh] overflow-auto rounded-lg bg-sunken px-3.5 py-3 text-xs leading-relaxed whitespace-pre-wrap text-ink-2">
          {log || 'Chưa có dòng nào.'}
        </pre>
      </Panel>
    </>
  )
}
