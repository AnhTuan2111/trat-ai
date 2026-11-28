// Chạy thử, theo màn Chạy thử trong Figma: thanh công cụ (tệp, tác vụ, model, nút Chạy) ở trên, ảnh trang có khung
// model tìm được bên trái, danh sách dòng bên phải. Chạy xong có dòng chữ thì gửi sang Gắn label thành bộ nháp.
// Đường dẫn ?file=<id> mở sẵn một tệp, ?run=<id> mở lại kết quả một lần chạy cũ.
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, pageUrl, type FileItem, type Recognizer, type Run, type Task } from '../api'
import { ItemList, PageOverlay } from '../components/ResultViewer'
import { Button, buttonClass, Chip, cx, Empty, PageHeader, Tabs } from '../components/ui'
import { modelName } from '../meaning'

export function PlaygroundPage() {
  const [params, setParams] = useSearchParams()
  const [files, setFiles] = useState<FileItem[]>([])
  const [tasks, setTasks] = useState<Task[]>([])
  const [models, setModels] = useState<Recognizer[]>([])
  const [fileId, setFileId] = useState(params.get('file') ?? '')
  const [page, setPage] = useState(0)
  const [task, setTask] = useState('ocr')
  const [model, setModel] = useState('')
  const [running, setRunning] = useState(false)
  const [saving, setSaving] = useState(false)
  const [result, setResult] = useState<Run | null>(null)
  const [loaded, setLoaded] = useState(false)
  const [active, setActive] = useState<number | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const navigate = useNavigate()

  useEffect(() => {
    Promise.all([api.files(), api.tasks(), api.models()])
      .then(([fileList, taskList, modelList]) => {
        setFiles(fileList)
        setTasks(taskList)
        setModels(modelList.recognizers)
        if (!params.get('run')) setModel(modelList.recognizers.find((item) => item.default)?.id ?? 'base')
        if (!params.get('file') && !params.get('run') && fileList[0]) setFileId(fileList[0].id)
        setLoaded(true)
      })
      .catch((error) => toast.error(error.message))
  }, [])

  useEffect(() => {
    const runId = params.get('run')
    if (!runId) return
    api.getRun(runId).then((run) => {
      setResult(run)
      setFileId(run.file_id)
      setPage(run.page)
      setTask(run.task)
      setModel(run.model)
    })
  }, [params])

  const file = files.find((item) => item.id === fileId)

  async function run() {
    if (!file) return
    setRunning(true)
    try {
      const done = await api.run({ file_id: file.id, page, task, model })
      setResult(done)
      setActive(null)
      setSelected(null)
      setParams({ run: done.id }, { replace: true })
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setRunning(false)
    }
  }

  async function toLabels() {
    if (!result) return
    setSaving(true)
    try {
      const created = await api.runToLabels(result.id)
      toast.success('Đã tạo dataset nháp')
      navigate(`/labels/edit?set=${encodeURIComponent(created.id)}`)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setSaving(false)
    }
  }

  function pick(id: string) {
    setFileId(id)
    setPage(0)
    setResult(null)
    setParams({ file: id }, { replace: true })
  }

  function turn(next: number) {
    setPage(next)
    setResult(null)
  }

  const items = result?.items ?? []
  const card = 'min-w-0 rounded-card border border-line bg-surface shadow-sm'

  return (
    <>
      <PageHeader title="Chạy thử" action={<Link to="/runs" className={buttonClass('ghost')}>Lịch sử</Link>} />

      <div className={cx(card, 'mb-4 flex flex-wrap items-center gap-3 p-3')}>
        <select className="input w-[300px]! max-w-full" aria-label="Tệp" value={fileId} onChange={(event) => pick(event.target.value)} disabled={!files.length}>
          {!files.length && <option value="">Chưa có tệp</option>}
          {files.map((item) => (
            <option key={item.id} value={item.id}>{item.name}</option>
          ))}
        </select>
        {file && file.pages > 1 && (
          <span className="flex items-center gap-1">
            <Button variant="ghost" className="w-9 px-0!" aria-label="Trang trước" disabled={page === 0} onClick={() => turn(page - 1)}>
              <ChevronLeft className="size-4" />
            </Button>
            <span className="measured min-w-12 text-center text-ink-2">{page + 1}/{file.pages}</span>
            <Button variant="ghost" className="w-9 px-0!" aria-label="Trang sau" disabled={page >= file.pages - 1} onClick={() => turn(page + 1)}>
              <ChevronRight className="size-4" />
            </Button>
          </span>
        )}
        <Tabs label="Tác vụ" value={task} onChange={setTask}
          items={tasks.map((item) => ({ id: item.id, name: TASK_TAB[item.id] ?? item.name, title: item.description }))} />
        <select className="input w-[240px]!" aria-label="Model đọc chữ" value={model} onChange={(event) => setModel(event.target.value)} disabled={task === 'seal'}>
          {models.map((item) => (
            <option key={item.id} value={item.id}>
              {modelName(item)}{item.default ? ' (đang dùng)' : ''}
            </option>
          ))}
        </select>
        <span className="flex-1" />
        <Button variant="primary" disabled={!file} busy={running} onClick={run}>
          {running ? 'Đang chạy' : 'Chạy'}
        </Button>
      </div>

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_440px]">
        <section className={cx(card, 'overflow-hidden')}>
          <div className="flex flex-wrap items-center gap-2.5 px-4 py-3">
            <h2 className="max-w-full truncate text-base" title={result?.summary}>{result ? (items.every((item) => item.kind === 'line') ? `${items.length} dòng` : result.summary) : file ? file.name : 'Kết quả'}</h2>
            {result?.route && <Chip className="shrink-0">{result.route === 'text' ? 'PDF có lớp text' : 'OCR'}</Chip>}
            <span className="flex-1" />
            {result && <span className="measured shrink-0 text-xs text-muted">{String(result.seconds).replace('.', ',')} giây trên CPU</span>}
            {result && items.some((item) => item.kind === 'line') && (
              <Button variant="outline" className="shrink-0" busy={saving} onClick={toLabels}>Gửi sang Gắn label</Button>
            )}
          </div>
          <div className="max-h-[calc(100vh-220px)] min-h-96 overflow-auto bg-sunken p-4">
            {result ? (
              <PageOverlay run={result} active={active} selected={selected} onActive={setActive} onSelect={setSelected} />
            ) : file ? (
              <img src={pageUrl(file.id, page)} alt={`Trang ${page + 1} của ${file.name}`} className="mx-auto block bg-sheet shadow-sm" />
            ) : loaded ? (
              <Empty title="Chưa có tệp nào" action={<Link to="/files" className={buttonClass('outline')}>Thêm tệp</Link>} />
            ) : (
              <span className="skeleton mx-auto block aspect-[1/1.41] w-full max-w-xl" />
            )}
          </div>
        </section>

        <section className={cx(card, 'flex max-h-[calc(100vh-170px)] flex-col p-3 xl:sticky xl:top-6')}>
          <div className="flex items-baseline justify-between px-1 pt-1 pb-3">
            <h2 className="text-base">{result && !items.every((item) => item.kind === 'line') ? 'Model tìm được' : 'Chữ model đọc được'}</h2>
            {items.some((item) => item.score !== undefined) && <span className="text-xs text-muted">confidence</span>}
          </div>
          {result ? (
            <ItemList run={result} active={active} selected={selected} onActive={setActive} onSelect={setSelected} />
          ) : (
            <p className="px-1 pb-2 text-muted">Bấm Chạy để xem chữ model đọc được.</p>
          )}
        </section>
      </div>
    </>
  )
}

// tên ngắn trên tab, đủ nghĩa khi đứng cạnh nhau; tên đầy đủ hiện khi rê chuột
const TASK_TAB: Record<string, string> = { ocr: 'Đọc chữ', fields: 'Chỗ điền', seal: 'Con dấu' }
