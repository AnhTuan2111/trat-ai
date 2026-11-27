// Dataset: các bộ label đã kiểm tra, xếp theo split (train, val, test), và hai cách tạo bộ mới:
// cắt dòng thật từ PDF có lớp text (pdf_lines.py) và sinh ảnh tự sinh (make_lines.py).
// Trang Kiểm tra chỗ điền (eval_fields.py, seal_check.py) cũng ở đây vì dùng chung ô chọn nguồn PDF.
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api, formatDate, type PdfDoc, type Recognizer, type SetRole } from '../api'
import { Button, CheckList, Chip, Empty, ErrorNote, Field, PageHeader, Panel, SkeletonRows, Table, Tabs, Td } from '../components/ui'
import { modelName, ROLES, setInfo, SPLITS } from '../meaning'
import { useLoad } from '../useLoad'

const stamp = () => new Date().toISOString().slice(5, 16).replace(/[-T:]/g, '')

async function queue(kind: string, params: Record<string, unknown>, done: string) {
  try {
    await api.createJob(kind, params)
    toast.success(done)
    return true
  } catch (error) {
    toast.error((error as Error).message)
    return false
  }
}

function SourceField({ value, onChange }: { value: string; onChange: (next: string) => void }) {
  return (
    <Field label="Nguồn PDF">
      <select className="input" value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="public">pages/public (30 văn bản)</option>
        <option value="uploads">PDF ở trang Tệp</option>
      </select>
    </Field>
  )
}

function PdfLinesForm({ onDone }: { onDone: () => void }) {
  const [source, setSource] = useState('public')
  const [name, setName] = useState(`pdf_${stamp()}`)
  const [docs, setDocs] = useState<PdfDoc[]>([])
  const [test, setTest] = useState<string[]>([])
  const [val, setVal] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    api.pdfDocs(source).then(setDocs).catch((error) => toast.error(error.message))
  }, [source])
  const overlap = test.some((doc) => val.includes(doc))
  const train = docs.length - new Set([...test, ...val]).size
  const items = docs.map((doc) => ({ id: doc.name, label: doc.name, note: `${doc.pages} trang` }))

  return (
    <Panel title="Cắt dòng từ PDF có lớp text">
      <form className="space-y-4 p-5" onSubmit={async (event) => {
        event.preventDefault()
        if (overlap) return
        setBusy(true)
        if (await queue('pdf_lines', { name, source, test, val }, 'Đã xếp hàng cắt dòng')) {
          setName(`pdf_${stamp()}`)
          onDone()
        }
        setBusy(false)
      }}>
        <div className="grid gap-4 sm:grid-cols-2">
          <SourceField value={source} onChange={(next) => { setSource(next); setTest([]); setVal([]) }} />
          <Field label="Tên"><input className="input measured" value={name} onChange={(event) => setName(event.target.value)} /></Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field group label="Văn bản test">
            <CheckList label="Văn bản test" items={items} value={test} onChange={setTest} empty="Không có PDF có lớp text." />
          </Field>
          <Field group label="Văn bản val">
            <CheckList label="Văn bản val" items={items} value={val} onChange={setVal} empty="Không có PDF có lớp text." />
          </Field>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <Button type="submit" variant="primary" busy={busy} disabled={overlap || !docs.length}>Cắt dòng</Button>
          <span className={overlap ? 'text-son' : 'text-muted'}>
            {overlap ? 'Một văn bản không được ở cả test và val.' : `Train: ${train} văn bản còn lại`}
          </span>
        </div>
      </form>
    </Panel>
  )
}

function SyntheticForm({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState(`syn_${stamp()}`)
  const [split, setSplit] = useState('train')
  const [count, setCount] = useState(2000)
  const [seed, setSeed] = useState(() => Math.floor(Math.random() * 10000))
  const [busy, setBusy] = useState(false)

  return (
    <Panel title="Sinh ảnh tự sinh">
      <form className="space-y-4 p-5" onSubmit={async (event) => {
        event.preventDefault()
        setBusy(true)
        if (await queue('make_lines', { name: `${name}_${split}`, count, seed }, `Đã xếp hàng sinh ${count} dòng`)) {
          setName(`syn_${stamp()}`)
          onDone()
        }
        setBusy(false)
      }}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Tên"><input className="input measured" value={name} onChange={(event) => setName(event.target.value)} /></Field>
          <Field label="Split">
            <select className="input" value={split} onChange={(event) => setSplit(event.target.value)}>
              <option value="train">Train</option>
              <option value="val">Val</option>
              <option value="test">Test</option>
            </select>
          </Field>
          <Field label="Số dòng"><input type="number" min={1} className="input measured" value={count} onChange={(event) => setCount(+event.target.value)} /></Field>
          <Field label="Seed"><input type="number" className="input measured" value={seed} onChange={(event) => setSeed(+event.target.value)} /></Field>
        </div>
        <Button type="submit" variant="primary" busy={busy}>Sinh</Button>
      </form>
    </Panel>
  )
}

export function DatasetsPage() {
  const { data: sets, error, reload } = useLoad(api.labelSets)
  const navigate = useNavigate()
  const [split, setSplit] = useState<'all' | SetRole>('all')
  const [creating, setCreating] = useState(false)
  const create = useRef<HTMLDivElement>(null)
  const shown = (sets ?? []).filter((set) => set.role !== 'draft' && (split === 'all' || set.role === split))

  // Tạo dataset mở hai form tạo ở cuối trang rồi cuộn tới đó
  useEffect(() => {
    if (creating) create.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [creating])

  return (
    <>
      <PageHeader title="Dataset" action={<Button variant="primary" onClick={() => setCreating(!creating)} aria-expanded={creating}>Tạo dataset</Button>} />
      <div className="mb-4">
        <Tabs label="Lọc theo split" value={split} onChange={setSplit}
          items={[{ id: 'all', name: 'Tất cả' }, { id: 'train', name: 'Train' }, { id: 'val', name: 'Val' }, { id: 'test', name: 'Test' }]} />
      </div>
      <Panel className="mb-8">
        {error && !sets ? (
          <ErrorNote message={error} onRetry={reload} />
        ) : !sets ? (
          <SkeletonRows rows={8} />
        ) : shown.length === 0 ? (
          <Empty title="Chưa có dataset nào" />
        ) : (
          <Table head={['Tên', 'Split', 'Nguồn', 'Số dòng', 'Cập nhật']}>
            {SPLITS.flatMap((split) => shown.filter((set) => set.role === split)).map((set) => (
              <tr key={set.id} onClick={() => navigate(`/labels/edit?set=${encodeURIComponent(set.id)}&from=datasets`)} className="cursor-pointer hover:bg-paper">
                <Td>
                  <span className="block font-medium text-ink">{set.name}</span>
                  <span className="measured block text-xs text-muted">{set.id}</span>
                </Td>
                <Td><span title={ROLES[set.role].title}><Chip tone={ROLES[set.role].tone}>{ROLES[set.role].name}</Chip></span></Td>
                <Td className="text-ink-2">{setInfo(set)}</Td>
                <Td className="measured">{set.count}</Td>
                <Td className="measured text-xs whitespace-nowrap text-muted">{formatDate(set.updated)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
      {creating && (
        <div ref={create} className="scroll-mt-6 grid items-start gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <PdfLinesForm onDone={reload} />
          <SyntheticForm onDone={reload} />
        </div>
      )}
    </>
  )
}

export function ChecksPage() {
  const [source, setSource] = useState('public')
  const [sealSource, setSealSource] = useState('public')
  const [model, setModel] = useState('base')
  const [models, setModels] = useState<Recognizer[]>([])
  const [busy, setBusy] = useState('')
  useEffect(() => {
    api.models().then((data) => {
      setModels(data.recognizers)
      setModel(data.recognizers.find((item) => item.default)?.id ?? 'base')
    }).catch((error) => toast.error(error.message))
  }, [])

  return (
    <>
      <PageHeader title="Kiểm tra chỗ điền" />
      <div className="grid items-start gap-6 xl:grid-cols-2">
        <Panel title="Chỗ điền số và ngày">
          <form className="space-y-4 p-5" onSubmit={async (event) => {
            event.preventDefault()
            setBusy('fields')
            await queue('eval_fields', { source, model }, 'Đã xếp hàng')
            setBusy('')
          }}>
            <SourceField value={source} onChange={setSource} />
            <Field label="Model đọc chữ">
              <select className="input" value={model} onChange={(event) => setModel(event.target.value)}>
                {models.map((item) => <option key={item.id} value={item.id}>{modelName(item)}</option>)}
              </select>
            </Field>
            <Button type="submit" variant="primary" busy={busy === 'fields'}>Chạy</Button>
          </form>
        </Panel>
        <Panel title="Con dấu">
          <form className="space-y-4 p-5" onSubmit={async (event) => {
            event.preventDefault()
            setBusy('seal')
            await queue('seal_check', { source: sealSource }, 'Đã xếp hàng')
            setBusy('')
          }}>
            <SourceField value={sealSource} onChange={setSealSource} />
            <Button type="submit" variant="primary" busy={busy === 'seal'}>Chạy</Button>
          </form>
        </Panel>
      </div>
    </>
  )
}
