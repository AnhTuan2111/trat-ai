// Trang Chạy thử (Figma: Flow 00 tới 12). Địa chỉ trang giữ đủ chỗ đang xem nên gửi link hay tải lại vẫn về chỗ cũ:
//   /try/<model>/<tệp hay đầu vào>?run=<lần chạy>&json=1&compare=<lần chạy khác>&edit=1
// Tệp này lo phần chung: danh sách đầu vào, lịch sử lần chạy, chạy, dừng, so sánh, chạy nhiều tệp. Phần riêng của từng model nằm ở
// files.tsx (model đọc tệp), data.tsx (model nhận dữ liệu) và chat.tsx.
import { PanelLeft, Play } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, originalUrl, pageUrl, sampleUrl, type FileItem, type ModelId, type Sample, type Trial } from '../../api'
import { forget, keep, loaders } from '../../cache'
import { DropAnywhere, DropZone } from '../../components/DropZone'
import { Segment, Title } from '../../components/kit'
import { ask } from '../../components/Overlay'
import { Paper } from '../../components/Paper'
import { Button, ErrorNote, IconButton, Spinner } from '../../components/ui'
import { msText, when } from '../../lib'
import { modelMeta, type ModelMeta } from '../../models'
import { useLoad } from '../../useLoad'
import { ChatWork } from './chat'
import { Compare } from './compare'
import { DataResult, DataSetup } from './data'
import { defaultOptions, FileResult, FileSetup, needsSetup } from './files'
import { Many } from './many'
import { Failed, Pane, RequestResponse, RunSelect, Steps } from './parts'
import { ModelPicker, newName, Side, type SideItem } from './Side'
import { pagesText, useTrial, WorkspaceContext, type Workspace } from './state'

// tệp mở gần nhất, để đổi trang hay đổi model rồi quay lại vẫn thấy tệp ấy
const LAST_FILE = 'trat.try.file'
const LAST_MODEL = 'trat.try.model'
const QUESTIONS: Partial<Record<ModelId, string>> = {
  'trat-ocr': 'Đọc chữ trên trang nào?', 'trat-extract': 'Trích thông tin của văn bản nào?', 'trat-summary': 'Tóm tắt văn bản nào?',
  'trat-sign-layout': 'Tìm chỗ ký trên văn bản nào?', 'trat-form': 'Điền từ tờ đơn nào?',
}

export function TryPage() {
  const { model } = useParams()
  const meta = modelMeta(model)
  if (!meta) return <Navigate to={`/try/${modelMeta(localStorage.getItem(LAST_MODEL) ?? '')?.id ?? 'trat-ocr'}`} replace />
  return <Work key={meta.id} meta={meta} />
}

function Work({ meta }: { meta: ModelMeta }) {
  const model = meta.id
  const isFile = meta.kind === 'file'
  const navigate = useNavigate()
  const { item: open = null } = useParams()
  const [params, setParams] = useSearchParams()
  const [hidden, setHidden] = useState(() => localStorage.getItem('trat.try.hidden') === '1')
  const [uploading, setUploading] = useState(false)
  const [picked, setPicked] = useState<string[] | null>(null)
  const [batch, setBatch] = useState<Record<string, Trial> | null>(null)
  const [batching, setBatching] = useState(false)
  const [starting, setStarting] = useState(false)

  const files = useLoad<FileItem[]>('files', loaders.files)
  const inputs = useLoad(isFile ? 'inputs:' : `inputs:${model}`, () => (isFile ? Promise.resolve([]) : api.inputs(model)))
  const last = useLoad(`last:${model}`, () => api.lastTrials(model))
  const file = isFile ? files.data?.find((f) => f.id === open) ?? null : null
  const opened = isFile ? file?.id ?? null : inputs.data?.some((x) => x.id === open) ? open : null
  const heads = useLoad(`trials:${model}:${opened}`, () => (opened ? api.trials(model, isFile ? { file_id: opened } : { input_id: opened }) : Promise.resolve([])))
  const runs = heads.data ?? []
  const runId = opened ? params.get('run') ?? runs[0]?.id ?? null : null
  const { trial, error: trialError, mark } = useTrial(runId, () => { heads.reload(); last.reload() })
  const view = params.get('json') ? 'json' : 'result'
  const compare = params.get('compare')
  const running = trial?.status === 'running'

  useEffect(() => { localStorage.setItem(LAST_MODEL, model) }, [model])
  useEffect(() => { if (isFile && opened) localStorage.setItem(LAST_FILE, opened) }, [isFile, opened])
  // mở trang mà chưa chọn tệp thì mở lại tệp gần nhất
  useEffect(() => {
    if (!isFile || open || !files.data) return
    const id = localStorage.getItem(LAST_FILE)
    if (files.data.some((f) => f.id === id)) navigate(`/try/${model}/${id}`, { replace: true })
  }, [isFile, open, files.data, model, navigate])

  const go = useCallback((id: string | null, query = '') => { setPicked(null); setBatch(null); navigate(`/try/${model}${id ? `/${id}` : ''}${query}`) }, [model, navigate])
  const set = useCallback((changes: Record<string, string | null>) => setParams((old) => {
    const next = new URLSearchParams(old)
    for (const [key, value] of Object.entries(changes)) if (value === null) next.delete(key)
    else next.set(key, value)
    return next
  }, { replace: true }), [setParams])

  function hide(value: boolean) {
    setHidden(value)
    localStorage.setItem('trat.try.hidden', value ? '1' : '0')
  }

  function changeModel(id: ModelId) {
    const next = modelMeta(id)!
    // kho tệp là chung, nên sang model đọc tệp khác thì vẫn mở tệp này
    navigate(`/try/${id}${next.kind === 'file' && file ? `/${file.id}` : ''}`)
  }

  async function upload(list: File[]) {
    if (!list.length) return
    setUploading(true)
    try {
      const saved = await api.upload(list)
      await files.reload()
      toast.success(`Đã thêm ${saved.length} tệp`)
      go(saved[0].id)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setUploading(false)
    }
  }

  async function addSample(sample: Sample) {
    setUploading(true)
    try {
      const saved = await api.useSample(sample.file)
      await files.reload()
      go(saved.id)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setUploading(false)
    }
  }

  const start = useCallback(async (item: string, page: number, options: Record<string, unknown> = {}) => {
    setStarting(true)
    try {
      const made = await api.startTrial({ model, page, options, ...(isFile ? { file_id: item } : { input_id: item }) })
      keep(`trial:${made.id}`, made)
      forget(`trials:${model}:${item}`)
      navigate(`/try/${model}/${item}?run=${made.id}`, { replace: item === opened })
      heads.reload()
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setStarting(false)
    }
  }, [model, isFile, navigate, opened, heads])

  async function rename(id: string, name: string) {
    try {
      if (isFile) await api.renameFile(id, name)
      else await api.changeInput(id, { name })
      await (isFile ? files : inputs).reload()
    } catch (error) {
      toast.error((error as Error).message)
    }
  }

  async function remove(item: SideItem) {
    const body = isFile ? 'Kết quả của mọi model trên tệp này cũng mất theo.' : 'Các lần chạy của mục này cũng mất theo.'
    if (!await ask({ title: `Xoá ${item.name}?`, body, ok: 'Xoá', danger: true })) return
    try {
      await (isFile ? api.deleteFile(item.id) : api.deleteInput(item.id))
      if (item.id === open) go(null)
      await (isFile ? files : inputs).reload()
    } catch (error) {
      toast.error((error as Error).message)
    }
  }

  const items = useMemo<SideItem[] | null>(() => {
    const ran = (id: string) => (last.data?.[id] ? `chạy ${when(last.data[id].created)}` : 'chưa chạy')
    const busy = (id: string) => (id === opened && running) || batch?.[id]?.status === 'running'
    if (isFile) return files.data?.map((f) => ({ id: f.id, name: f.name, ts: f.created, running: busy(f.id), meta: `${f.pages} trang, ${busy(f.id) ? 'đang chạy' : ran(f.id)}` })) ?? null
    return inputs.data?.map((x) => ({ id: x.id, name: x.name, ts: x.updated, running: busy(x.id), meta: busy(x.id) ? 'đang chạy' : ran(x.id) })) ?? null
  }, [isFile, files.data, inputs.data, last.data, opened, running, batch])

  const workspace = useMemo<Workspace>(() => ({
    model, busy: starting || running,
    run: async (name, data, options, asNew) => {
      try {
        const saved = opened && !asNew ? await api.changeInput(opened, { data }) : await api.addInput(model, name, data)
        await inputs.reload()
        await start(saved.id, 0, options)
      } catch (error) {
        toast.error((error as Error).message)
      }
    },
  }), [model, starting, running, opened, inputs, start])

  const name = items?.find((x) => x.id === opened)?.name
  const head = runs.find((r) => r.id === runId) ?? trial
  const editing = !isFile && (!opened || !!params.get('edit') || (heads.data !== null && !runs.length && !trial))
  const chat = model === 'trat-chat'

  const picks = picked?.map((id) => files.data?.find((f) => f.id === id)).filter((f): f is FileItem => !!f) ?? []
  const lead = hidden && (
    <>
      <IconButton label="Hiện cột đầu vào" onClick={() => hide(false)}><PanelLeft className="size-4" aria-hidden /></IconButton>
      <ModelPicker compact model={model} onChange={changeModel} />
    </>
  )
  const bar = (title: string, info: string, ...right: React.ReactNode[]) => (
    <header className="flex h-[60px] shrink-0 items-center gap-2.5 border-b border-border px-5 max-lg:h-auto max-lg:flex-wrap max-lg:px-4 max-lg:py-2.5">
      {lead}
      <h1 className="min-w-0 truncate text-[15px] leading-6" title={title}>{title}</h1>
      <span className="shrink-0 text-[13px] text-muted-foreground">{info}</span>
      <span className="flex-1" />
      {right.map((node, i) => <span key={i} className="contents">{node}</span>)}
    </header>
  )
  const viewSwitch = <Segment label="Cách xem" value={view} onChange={(v) => set({ json: v === 'json' ? '1' : null })} items={[{ id: 'result', name: 'Kết quả' }, { id: 'json', name: 'JSON' }]} />

  let body: React.ReactNode
  if (picked) {
    body = (
      <Many model={model} files={picks} trials={batch} busy={batching} bar={bar} onCancel={() => { setPicked(null); setBatch(null) }}
        onRemove={(id) => setPicked(picked.filter((x) => x !== id))} onOpen={(id) => go(id)}
        onTrials={(update) => setBatch(update)} onBusy={(on) => { setBatching(on); if (!on) last.reload() }} />
    )
  } else if (chat) {
    body = <ChatWork key={opened ?? 'new'} id={opened} name={name} bar={bar} view={view} viewSwitch={viewSwitch} onSaved={(id) => { inputs.reload(); last.reload(); if (id !== opened) navigate(`/try/${model}/${id}`, { replace: true }) }} />
  } else if (isFile && !file) {
    body = files.error
      ? <ErrorNote message={files.error} onRetry={files.reload} />
      : <>{bar(open && files.data ? 'Không có tệp này' : 'Bắt đầu', '')}<First question={QUESTIONS[model]!} busy={uploading} onFiles={upload} onSample={addSample} /></>
  } else if (!isFile && editing) {
    body = <DataSetup key={`${opened}:${params.get('edit')}`} model={model} id={opened} bar={bar} title={name ?? newName(model)} onCancel={opened && runs.length ? () => set({ edit: null }) : undefined} />
  } else if (trialError) {
    body = <>{bar(name ?? '', '')}<ErrorNote message={trialError} onRetry={() => set({ run: null })} /></>
  } else if (compare && trial && !running) {
    body = <Compare model={model} file={file} runs={runs} a={compare} b={trial.id} bar={bar} title={name ?? ''} onPick={(a, b) => set({ compare: a, run: b })} onBack={() => set({ compare: null })} />
  } else {
    const okRuns = runs.filter((r) => r.status === 'ok' || (r.status === 'stopped' && model === 'trat-ocr'))
    const other = okRuns.find((r) => r.id !== runId)
    body = (
      <FileOrData key={opened} meta={meta} file={file} id={opened!} trial={trial} loading={heads.data === null || (!!runId && !trial)} busy={starting} view={view} mark={mark}
        ran={last.data?.[opened!]?.ms ?? null} start={start} title={name ?? ''} bar={bar} setup={!!params.get('edit')} onSetup={(on) => set({ edit: on ? '1' : null, run: null })}
        tools={head && trial ? [
          <RunSelect key="runs" runs={runs.length ? runs : [head]} current={head} onPick={(id) => set({ run: id })} onCompare={other && trial.status !== 'running' && trial.result ? () => set({ compare: other.id }) : undefined} />,
          trial.status !== 'running' && trial.result && viewSwitch,
        ] : []} />
    )
  }

  return (
    <WorkspaceContext value={workspace}>
      <div className="flex min-h-0 flex-1 max-lg:flex-col lg:h-[calc(100dvh-var(--topbar))] lg:flex-none">
        {!hidden && (
          <Side meta={meta} items={items} current={opened} picked={picked} onPicked={(ids) => { setPicked(ids?.length ? ids : null); if (!batching) setBatch(null) }} onModel={changeModel} onOpen={(id) => go(id)} onNew={() => go(null)}
            onUpload={upload} uploading={uploading} onRename={rename} onDelete={remove} onHide={() => hide(true)}
            download={isFile ? (id) => originalUrl(files.data!.find((f) => f.id === id)!) : undefined} />
        )}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-background">{body}</div>
        {isFile && <DropAnywhere onFiles={upload} />}
      </div>
    </WorkspaceContext>
  )
}

function First({ question, busy, onFiles, onSample }: { question: string; busy: boolean; onFiles: (files: File[]) => void; onSample: (sample: Sample) => void }) {
  const samples = useLoad('samples', api.samples)
  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-muted px-6 py-10">
      <div className="mx-auto max-w-[880px] space-y-7">
        <Title>{question}</Title>
        <DropZone className="h-[220px]" title="Thả tệp vào đây" sub="PDF, ảnh chụp hay ảnh quét. Tệp được giữ lại để thử với mọi model." busy={busy} onFiles={onFiles} />
        {!!samples.data?.length && (
          <section>
            <h2 className="text-sm">Thử với văn bản mẫu</h2>
            <div className="mt-3 grid gap-4 sm:grid-cols-3">
              {samples.data.map((sample) => (
                <button key={sample.file} type="button" disabled={busy} onClick={() => onSample(sample)}
                  className="press overflow-clip rounded-xl bg-background text-left shadow-e1 hover:shadow-e2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
                  <span className="block h-40 overflow-hidden bg-white"><img src={sampleUrl(sample)} alt="" className="w-full" loading="lazy" /></span>
                  <span className="block px-3.5 py-3"><span className="block truncate text-sm font-semibold">{sample.title}</span><span className="block text-xs text-muted-foreground">{sample.note}</span></span>
                </button>
              ))}
            </div>
          </section>
        )}
      </div>
    </div>
  )
}

// vì sao model này nhanh hay chậm trên tệp này, để người dùng biết trước khi bấm Chạy
function readyNote(model: ModelId, file: FileItem, read: boolean, ran: number | null) {
  if (ran) return `Lần gần nhất mất ${msText(ran)}.`
  if (model === 'trat-ocr') return file.pages > 1 ? 'Trát đọc trang đang xem trước, rồi tới các trang còn lại.' : 'Bấm Chạy để Trát đọc trang này.'
  if (file.has_text) return 'PDF này có sẵn lớp chữ nên Trát đọc thẳng, không cần OCR.'
  if (read) return 'Trát dùng lại chữ OCR đã đọc trên tệp này.'
  if (model === 'trat-extract') return file.pages > 2 ? 'Bản quét: Trát đọc chữ trang đầu và trang cuối rồi mới trích.' : 'Bản quét: Trát đọc chữ rồi mới trích.'
  return `Bản quét: Trát đọc chữ ${file.pages > 1 ? `${file.pages} trang ` : ''}rồi mới ${model === 'trat-summary' ? 'tóm tắt' : 'điền'}.`
}

function FileOrData({ meta, file, id, trial, loading, busy, view, mark, ran, start, title, bar, tools, setup, onSetup }: {
  meta: ModelMeta; file: FileItem | null; id: string; trial: Trial | null; loading: boolean; busy: boolean; view: string
  mark: ReturnType<typeof useTrial>['mark']; ran: number | null; start: (id: string, page: number, options?: Record<string, unknown>) => Promise<void>; title: string
  bar: (title: string, info: string, ...right: React.ReactNode[]) => React.ReactNode; tools: React.ReactNode[]; setup: boolean; onSetup: (on: boolean) => void
}) {
  const [page, setPage] = useState(0)
  const [active, setActive] = useState<string | null>(null)
  // lựa chọn trước khi chạy: khuôn của trat-form, các trang của trat-sign-layout
  const [options, setOptions] = useState<Record<string, unknown>>(() => defaultOptions(meta.id, file))
  const [editing, setEditing] = useState(false)
  const read = useLoad('last:trat-ocr', () => api.lastTrials('trat-ocr'))
  const running = trial?.status === 'running'
  const model = meta.id
  const info = file ? pagesText(file) : ''
  // chạy lại hay mở lại màn chọn thì giữ khuôn, giữ trang của lần đang xem
  const same = { ...options, ...(trial?.result?.template ? { template: trial.result.template.id } : {}), ...(trial?.result?.sent ? { pages: trial.result.sent } : {}) }
  const again = () => start(id, page, same)
  const stop = <Button size="sm" disabled={trial?.progress?.stopping} onClick={() => api.stopTrial(trial!.id).catch((error: Error) => toast.error(error.message))}>{trial?.progress?.stopping ? 'Đang dừng' : 'Dừng'}</Button>
  const play = (label: string, onClick: () => void, disabled = false) => <Button variant="primary" size="sm" busy={busy} disabled={disabled} onClick={onClick}>{!busy && <Play className="size-3.5 fill-current" aria-hidden />}{label}</Button>

  if (loading) return <>{bar(title, info)}<div className="grid flex-1 place-items-center bg-muted"><Spinner className="size-6" /></div></>

  // model phải chọn trước khi chạy: khuôn biểu mẫu, trang gửi tìm chỗ ký
  if (file && needsSetup(model, file) && (!trial || setup)) {
    const ready = model !== 'trat-form' || !!options.template
    return (
      <>
        {bar(title, info, !editing && trial && <Button size="sm" onClick={() => onSetup(false)}>Về kết quả</Button>, !editing && play('Chạy', () => start(id, page, options), !ready))}
        <FileSetup model={model} file={file} options={options} setOptions={setOptions} onEditing={setEditing} />
      </>
    )
  }

  const paper = file && <Paper url={pageUrl(file, page)} alt={`Trang ${page + 1} của ${file.name}`} page={page} pages={file.pages} onPage={setPage} />
  if (!trial) {
    return (
      <>
        {bar(title, info, play('Chạy', () => start(id, page, options)))}
        <div className="flex min-h-0 flex-1 max-lg:flex-col">
          {paper}
          <section className="flex w-[52%] max-w-[620px] min-w-[400px] shrink-0 flex-col items-center justify-center gap-1.5 border-l border-border bg-background px-8 text-center max-lg:w-full max-lg:max-w-none max-lg:min-w-0 max-lg:border-l-0 max-lg:py-12">
            <h2 className="text-xl">Chưa chạy lần nào</h2>
            <p className="max-w-[40ch] text-muted-foreground">{file && readyNote(model, file, !!read.data?.[file.id], ran)}</p>
          </section>
        </div>
      </>
    )
  }

  const edit = model === 'trat-search' ? null : !file ? <Button size="sm" onClick={() => onSetup(true)}>Sửa đầu vào</Button> : needsSetup(model, file) ? <Button size="sm" onClick={() => { setOptions(same); onSetup(true) }}>{model === 'trat-form' ? 'Đổi khuôn' : 'Chọn trang'}</Button> : null
  const right = [...tools, !running && edit, running ? stop : model === 'trat-search' ? null : <Button key="again" size="sm" busy={busy} onClick={again}>Chạy lại</Button>]
  if (running && !(model === 'trat-ocr' && trial.result)) {
    const steps = <Steps trial={trial} estimate={ran ? `Lần gần nhất mất ${msText(ran)}.` : undefined} />
    return (
      <>
        {bar(title, info, ...right)}
        {file ? <div className="flex min-h-0 flex-1 max-lg:flex-col">{paper}<Pane title="Đang chạy" facts={trial.progress ? [`${Math.round(trial.progress.seconds)} giây`] : []}>{steps}</Pane></div>
          : <div className="flex-1 bg-muted px-8 py-12"><div className="mx-auto max-w-[560px] rounded-card bg-background py-2 shadow-e1">{steps}</div></div>}
      </>
    )
  }
  if (!trial.result) {
    const failed = <Failed trial={trial} onRetry={again} />
    return <>{bar(title, info, ...right)}<div className="flex min-h-0 flex-1 max-lg:flex-col">{paper}{file ? <Pane title="Kết quả">{failed}</Pane> : <div className="flex-1 bg-muted">{failed}</div>}</div></>
  }
  return (
    <>
      {bar(title, info, ...right)}
      {view === 'json' && !running ? <RequestResponse trial={trial} />
        : file ? <FileResult key={trial.id} file={file} trial={trial} result={trial.result} page={page} setPage={setPage} active={active} setActive={setActive} mark={mark} />
          : <DataResult key={trial.id} trial={trial} result={trial.result} mark={mark} id={id} />}
    </>
  )
}
