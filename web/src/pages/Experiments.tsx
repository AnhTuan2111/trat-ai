// Experiment: mỗi lần fine-tune VietOCR là một run, ghi lại dữ liệu, tham số, trạng thái và điểm test.
// Ô chọn dữ liệu chỉ hiện đúng split; máy chủ chặn thêm lần nữa (jobs._check_roles). Train xong máy chủ tự xếp
// hàng chấm trên mọi tập test nếu bật "Chấm trên tập test khi xong".
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { api, formatDate, type Job, type LabelSet, type Recognizer } from '../api'
import { duration, isActive, JobStatusBadge } from '../components/JobStatus'
import { Button, CheckList, Empty, ErrorNote, Field, PageHeader, Panel, SkeletonRows, Table, Td } from '../components/ui'
import { setInfo, shortSet } from '../meaning'
import { useLoad } from '../useLoad'

const stamp = () => new Date().toISOString().slice(5, 16).replace(/[-T:]/g, '')

function TrainForm({ sets, onCreated }: { sets: LabelSet[]; onCreated: () => void }) {
  const [name, setName] = useState(`run_${stamp()}`)
  const [train, setTrain] = useState<string[]>([])
  const [val, setVal] = useState<string[]>([])
  const [iters, setIters] = useState(1500)
  const [lr, setLr] = useState(0.0001)
  const [batch, setBatch] = useState(32)
  const [scoreAfter, setScoreAfter] = useState(true)
  const [busy, setBusy] = useState(false)

  // hai bộ trùng tên ngắn (real_val ở experiments và ở datasets/web_pdf) thì ghi thêm đường dẫn để phân biệt
  const twins = (set: LabelSet) => sets.filter((other) => other.name === set.name).length > 1
  const item = (set: LabelSet) => ({
    id: set.id,
    label: set.name,
    note: `${set.count} dòng`,
    detail: twins(set) ? `${setInfo(set)}, ${set.id}` : setInfo(set),
  })
  const ready = train.length > 0 && val.length > 0 && /^[A-Za-z0-9_-]+$/.test(name)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!ready) return
    setBusy(true)
    try {
      await api.createJob('finetune', { name, train, val, iters, lr, batch_size: batch, score_after: scoreAfter })
      toast.success(`Đã xếp hàng ${name}`)
      setName(`run_${stamp()}`)
      onCreated()
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Panel title="Run mới" className="xl:sticky xl:top-8">
      <form onSubmit={submit} className="space-y-4 p-5">
        <Field group label="Train">
          <CheckList label="Train" items={sets.filter((set) => set.role === 'train').map(item)} value={train} onChange={setTrain} empty="Chưa có dataset train." />
        </Field>
        <Field group label="Val">
          <CheckList label="Val" items={sets.filter((set) => set.role === 'val').map(item)} value={val} onChange={setVal} empty="Chưa có dataset val." />
        </Field>
        <Field label="Tên run">
          <input className="input measured" value={name} onChange={(event) => setName(event.target.value)} />
        </Field>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Iter"><input type="number" min={50} step={50} className="input measured" value={iters} onChange={(event) => setIters(+event.target.value)} /></Field>
          <Field label="lr"><input type="number" step="0.00005" className="input measured" value={lr} onChange={(event) => setLr(+event.target.value)} /></Field>
          <Field label="Batch"><input type="number" min={1} className="input measured" value={batch} onChange={(event) => setBatch(+event.target.value)} /></Field>
        </div>
        <label className="flex items-center gap-3">
          <input type="checkbox" checked={scoreAfter} onChange={(event) => setScoreAfter(event.target.checked)} />
          <span>Chấm trên tập test khi xong</span>
        </label>
        <Button type="submit" variant="primary" className="w-full" busy={busy} disabled={!ready}>Train</Button>
      </form>
    </Panel>
  )
}

function RunTable({ jobs, models }: { jobs: Job[]; models: Recognizer[] }) {
  if (!jobs.length) return <Empty title="Chưa có run nào" />
  return (
    <Table head={['Run', 'Train', 'Val', 'Iter', 'lr', 'Trạng thái', 'Thời gian', 'CER real_test']}>
      {jobs.map((job) => {
        const model = models.find((item) => item.id === `model/vietocr/${String(job.params.name)}.pth`)
        const cer = model?.trained_on?.keys.includes('real_test') ? 'đã học' : model?.scores.real_test
        return (
          <tr key={job.id} className="hover:bg-paper">
            <Td>
              <Link to={`/queue/${job.id}`} className="font-medium text-ink underline decoration-field underline-offset-4 hover:text-son">
                {String(job.params.name)}
              </Link>
              <span className="measured block text-xs text-muted">{formatDate(job.created)}</span>
            </Td>
            <Td className="text-ink-2">{((job.params.train as string[]) ?? []).map(shortSet).join(', ')}</Td>
            <Td className="text-ink-2">{((job.params.val as string[]) ?? []).map(shortSet).join(', ')}</Td>
            <Td className="measured">{String(job.params.iters)}</Td>
            <Td className="measured">{String(job.params.lr)}</Td>
            <Td><JobStatusBadge status={job.status} /></Td>
            <Td className="measured text-xs whitespace-nowrap text-muted">{duration(job)}</Td>
            <Td className={cer === 'đã học' ? 'whitespace-nowrap text-xs text-muted' : 'measured text-ink-2'}>{cer?.replace('.', ',') ?? ''}</Td>
          </tr>
        )
      })}
    </Table>
  )
}

export function ExperimentsPage() {
  const sets = useLoad(api.labelSets)
  const jobs = useLoad(api.jobs, [], 5000)
  const models = useLoad(api.models, [], 10000)
  const runs = (jobs.data ?? []).filter((job) => job.kind === 'finetune')
  const running = runs.some(isActive)

  return (
    <>
      <PageHeader title="Experiment" />
      <div className="grid items-start gap-6 xl:grid-cols-[360px_minmax(0,1fr)]">
        {sets.error && !sets.data ? (
          <Panel><ErrorNote message={sets.error} onRetry={sets.reload} /></Panel>
        ) : !sets.data ? (
          <Panel><SkeletonRows rows={6} columns={1} /></Panel>
        ) : (
          <TrainForm sets={sets.data} onCreated={jobs.reload} />
        )}
        <Panel title="Run đã chạy" action={running && <Link to="/queue" className="text-ink-2 underline decoration-field underline-offset-4">Đang chạy</Link>}>
          {jobs.error && !jobs.data ? (
            <ErrorNote message={jobs.error} onRetry={jobs.reload} />
          ) : !jobs.data ? (
            <SkeletonRows />
          ) : (
            <RunTable jobs={runs} models={models.data?.recognizers ?? []} />
          )}
        </Panel>
      </div>
    </>
  )
}
