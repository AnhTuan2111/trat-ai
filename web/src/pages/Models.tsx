// Model: bảng CER, mỗi hàng một model, mỗi cột một tập test. Ô thấp nhất mỗi cột tô xanh; ô của tập mà model
// đã học lúc train thì gạch đi, vì điểm đó là điểm giả. Ô trống có nút Chấm để xếp hàng chấm.
import { useState } from 'react'
import { toast } from 'sonner'
import { api, formatDate, type Job, type LabelSet, type Recognizer } from '../api'
import { isActive } from '../components/JobStatus'
import { Button, Chip, cx, Empty, ErrorNote, PageHeader, Panel, SkeletonRows, Spinner, Table, Td } from '../components/ui'
import { cerValue, hasSeen, modelName, setInfo, shortSet, TEST_ORDER } from '../meaning'
import { useLoad } from '../useLoad'

type Data = { models: Recognizer[]; paddle: Awaited<ReturnType<typeof api.models>>['paddle']; sets: LabelSet[]; jobs: Job[] }

async function loadAll(): Promise<Data> {
  const [models, sets, jobs] = await Promise.all([api.models(), api.labelSets(), api.jobs()])
  return { models: models.recognizers, paddle: models.paddle, sets, jobs }
}

function trainedText(model: Recognizer) {
  if (model.id === 'base') return 'VietOCR gốc'
  if (!model.trained_on) return ''
  return model.trained_on.train.map(shortSet).join(', ')
}

export function ModelsPage() {
  const { data, error, reload } = useLoad(loadAll, [], 5000)
  const [busy, setBusy] = useState<string | null>(null)

  if (error && !data) return <Panel><ErrorNote message={error} onRetry={reload} /></Panel>

  // mỗi tên ngắn (key) một cột; hai tệp cùng tên ngắn thì giữ tệp đầu
  const tests: LabelSet[] = []
  for (const set of data?.sets ?? []) {
    if (set.role === 'test' && !tests.some((other) => other.name === set.name)) tests.push(set)
  }
  tests.sort((a, b) => {
    const rank = (set: LabelSet) => (TEST_ORDER.includes(set.name) ? TEST_ORDER.indexOf(set.name) : 99)
    return rank(a) - rank(b)
  })

  const pending = new Set(
    (data?.jobs ?? []).filter((job) => job.kind === 'score' && isActive(job)).map((job) => `${job.params.model}|${job.params.set}`),
  )
  const best: Record<string, number> = {}
  for (const set of tests) {
    const values = (data?.models ?? []).filter((model) => !hasSeen(model, set.name)).map((model) => cerValue(model.scores[set.name])).filter((value) => !isNaN(value))
    if (values.length) best[set.name] = Math.min(...values)
  }
  const models = [...(data?.models ?? [])].sort((a, b) => {
    const value = (model: Recognizer) => (hasSeen(model, 'real_test') ? Infinity : cerValue(model.scores.real_test))
    return (isNaN(value(a)) ? Infinity : value(a)) - (isNaN(value(b)) ? Infinity : value(b))
  })
  const missing = models.flatMap((model) =>
    tests.filter((set) => !model.scores[set.name] && !hasSeen(model, set.name) && !pending.has(`${model.id}|${set.id}`)).map((set) => ({ model, set })),
  )

  async function score(pairs: { model: Recognizer; set: LabelSet }[], key: string) {
    setBusy(key)
    let queued = 0
    for (const { model, set } of pairs) {
      try {
        await api.createJob('score', { model: model.id, set: set.id })
        queued += 1
      } catch (problem) {
        toast.error(`${modelName(model)} trên ${set.name}: ${(problem as Error).message}`)
      }
    }
    if (queued) toast.success(`Đã xếp hàng ${queued} việc chấm`)
    setBusy(null)
    reload()
  }

  // đổi model mặc định có nút Hoàn tác, vì Chạy thử và mọi lần chấm sau đó đều dùng model này
  async function makeDefault(model: Recognizer) {
    const before = models.find((item) => item.default)
    await api.setDefault(model.id)
    reload()
    toast.success(`Đang dùng ${modelName(model)}`, before && {
      action: { label: 'Hoàn tác', onClick: () => api.setDefault(before.id).then(reload) },
    })
  }

  return (
    <>
      <PageHeader
        title="Model"
        action={
          missing.length > 0 && (
            <Button variant="outline" busy={busy === 'all'} onClick={() => score(missing, 'all')}
              title="CER trên tập test, thấp hơn là tốt hơn. Ô trống là model chưa được chấm trên tập test đó.">
              Chấm {missing.length} ô trống
            </Button>
          )
        }
      />

      <Panel className="mb-4">
        {!data ? (
          <SkeletonRows rows={6} columns={5} />
        ) : (
          <Table head={['Model', ...tests.map((set) => (
            <span key={set.id} title={`${setInfo(set)}, ${set.count} dòng. CER, thấp hơn là tốt hơn`}>{set.name}</span>
          )), '']}>
            {models.map((model) => (
              <tr key={model.id}>
                <Td className="min-w-56">
                  <span className="block font-medium text-ink">{modelName(model)}</span>
                  <span className="block text-xs text-muted" title={model.updated ? formatDate(model.updated) : undefined}>{trainedText(model)}</span>
                </Td>
                {tests.map((set) => {
                  const value = model.scores[set.name]
                  const seen = hasSeen(model, set.name)
                  const waiting = pending.has(`${model.id}|${set.id}`)
                  const top = !seen && value && cerValue(value) === best[set.name]
                  return (
                    <Td key={set.id} className="whitespace-nowrap">
                      {seen ? (
                        <span title="Model đã học dataset này lúc train, điểm không dùng được" className="text-xs text-muted">
                          {value && <span className="measured mr-2 line-through">{value.replace('.', ',')}</span>}
                          đã học
                        </span>
                      ) : waiting ? (
                        <span className="inline-flex items-center gap-2 text-xs text-ink-2"><Spinner className="size-3" /> đang chấm</span>
                      ) : value ? (
                        <span className={cx('measured', top ? 'text-ok' : 'text-ink-2')}>
                          {value.replace('.', ',')}
                        </span>
                      ) : (
                        <Button variant="ghost" className="h-8 px-2.5 text-xs" busy={busy === `${model.id}|${set.id}`}
                          onClick={() => score([{ model, set }], `${model.id}|${set.id}`)}>
                          Chấm
                        </Button>
                      )}
                    </Td>
                  )
                })}
                <Td className="text-right">
                  {model.default ? (
                    <Chip tone="person">Đang dùng</Chip>
                  ) : (
                    <Button variant="ghost" onClick={() => makeDefault(model)}>Dùng model này</Button>
                  )}
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>


      <Panel title="Model PaddleOCR">
        {!data || data.paddle.length === 0 ? (
          <Empty title="Chưa tải model PaddleOCR nào" />
        ) : (
          <Table head={['Tên', 'Dùng để', 'Dung lượng']}>
            {data.paddle.map((item) => (
              <tr key={item.name} title={`model/paddlex/official_models, cập nhật ${formatDate(item.updated)}`}>
                <Td className="measured text-ink">{item.name}</Td>
                <Td className="text-ink-2">{item.role}</Td>
                <Td className="measured text-xs text-muted">{String(item.size_mb).replace('.', ',')} MB</Td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </>
  )
}
