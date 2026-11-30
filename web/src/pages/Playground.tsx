// Trang Chạy thử, theo các màn Playground trong Figma (Flow 1): thanh công cụ (tệp, Tải tệp lên, chọn model trat-*,
// nút Chạy), bên trái ảnh trang, bên phải kết quả với ba tab: Trường (đọc theo từng trường), JSON (output hệ thống sẽ
// nhận) và Gọi API (lệnh curl gọi lại đúng request đó). Máy chủ dựng đầu vào như hệ thống quản lý văn bản dựng
// (server/playground.py), nên kết quả ở đây giống kết quả khi chạy thật.
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, pageUrl, type FileItem, type ModelId, type TryResult } from '../api'
import { CodeBlock, FieldRow } from '../components/blocks'
import { DropZone } from '../components/DropZone'
import { Badge, Button, buttonClass, Empty, PageHeader, Panel, Select, SkeletonRows, Tabs } from '../components/ui'

const MODELS: { id: ModelId; name: string }[] = [
  { id: 'trat-ocr', name: 'trat-ocr' },
  { id: 'trat-extract', name: 'trat-extract' },
  { id: 'trat-classify', name: 'trat-classify' },
  { id: 'trat-sign-layout', name: 'trat-sign-layout' },
]
type View = 'fields' | 'json' | 'api'
type Suggested = { value: string; confidence: number } | null

const EXTRACT_FIELDS: [string, string][] = [
  ['symbolNumber', 'Số ký hiệu'], ['documentDate', 'Ngày ban hành'], ['docType', 'Loại văn bản'], ['abstractText', 'Trích yếu'],
  ['signerName', 'Người ký'], ['urgency', 'Độ khẩn'], ['secrecy', 'Độ mật'], ['signerTitle', 'Chức vụ người ký'],
  ['issuingOrgName', 'Cơ quan ban hành'],
]
const CLASSIFY_FIELDS: [string, string][] = [['docType', 'Loại văn bản'], ['urgency', 'Độ khẩn'], ['secrecy', 'Độ mật'], ['field', 'Lĩnh vực']]
const LAYOUT_FIELDS: [string, string][] = [['numberLine', 'Dòng số'], ['dateLine', 'Ngày ban hành'], ['endMark', 'Dấu kết thúc'], ['recipientsLine', 'Nơi nhận']]

const seconds = (n: number) => `${n.toFixed(1).replace('.', ',')} giây`

// chuỗi chữ lấy từ văn bản (không phải danh mục hay toạ độ) thay bằng chỗ giữ chỗ khi hiện lệnh curl mẫu (issue #19)
const PLACEHOLDER: Record<string, string> = { text: '<chữ văn bản>', abstract: '<trích yếu>', signers: '<họ tên>' }

function maskData(value: unknown, key = '', inLines = false): unknown {
  if (key === 'catalogs') return value
  if (Array.isArray(value)) return value.map((item) => (key === 'signers' ? PLACEHOLDER.signers : maskData(item, '', inLines || key === 'lines')))
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value as Record<string, unknown>).map(([k, v]) => [k, maskData(v, k, inLines)]))
  }
  if (typeof value === 'string' && key in PLACEHOLDER) return inLines && key === 'text' ? '<chữ dòng>' : PLACEHOLDER[key]
  return value
}

// request mẫu: cùng cấu trúc với request vừa gửi, chữ của văn bản trong <du_lieu> đã thay bằng chỗ giữ chỗ
function maskRequest(request: Record<string, unknown>) {
  const masked = structuredClone(request) as { messages?: { content?: { type: string; text?: string }[] }[] }
  for (const message of masked.messages ?? []) {
    for (const part of message.content ?? []) {
      const found = part.type === 'text' && part.text?.match(/^<du_lieu>([\s\S]*)<\/du_lieu>$/)
      if (found) part.text = `<du_lieu>${JSON.stringify(maskData(JSON.parse(found[1])))}</du_lieu>`
    }
  }
  return masked as Record<string, unknown>
}

function curl(request: Record<string, unknown>, short: boolean) {
  let body = JSON.stringify(request)
  if (short && body.length > 600) body = body.slice(0, 560) + '…'
  return `curl ${window.location.origin}/v1/chat/completions \\\n  -H "Authorization: Bearer $TRAT_API_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '${body.replace(/'/g, "'\\''")}'`
}

function Fields({ result }: { result: TryResult }) {
  const out = result.output as Record<string, unknown>
  if (result.model === 'trat-ocr') {
    if (!result.boxes.length) return <Empty title="Không đọc được dòng chữ nào trên trang này." />
    return (
      <div>
        {result.boxes.map((box, index) => (
          <FieldRow key={index} name={`Dòng ${index + 1}`} value={box.label} confidence={box.score} />
        ))}
      </div>
    )
  }
  if (result.model === 'trat-sign-layout') {
    const text = (id: unknown) => (typeof id === 'string' ? result.line_text?.[id] ?? id : null)
    const blocks = (out.signBlocks as { titleLines: string[]; nameLine: string }[]) ?? []
    return (
      <div>
        {LAYOUT_FIELDS.map(([key, name]) => <FieldRow key={key} name={name} value={text(out[key])} />)}
        {blocks.map((block, index) => (
          <FieldRow key={index} name={`Khối chữ ký ${index + 1}`} value={[...block.titleLines.map(text), text(block.nameLine)].join(' / ')} />
        ))}
        <FieldRow name="Độ tin cậy chung" value={out.confidence == null ? null : String(out.confidence).replace('.', ',')} />
      </div>
    )
  }
  const fields = result.model === 'trat-extract' ? EXTRACT_FIELDS : CLASSIFY_FIELDS
  return (
    <div>
      {fields.map(([key, name]) => {
        const item = out[key] as Suggested
        return <FieldRow key={key} name={name} value={item ? item.value : null} confidence={item ? item.confidence : null} />
      })}
    </div>
  )
}

function Overlay({ result }: { result: TryResult }) {
  const { width, height, url } = result.image
  const stroke = Math.max(2, width / 500)
  return (
    <div className="relative mx-auto" style={{ maxWidth: width }}>
      <img src={url} alt="Trang đã chạy" className="block w-full bg-sheet shadow-sm" />
      {result.boxes.length > 0 && (
        <svg viewBox={`0 0 ${width} ${height}`} className="absolute inset-0 size-full" role="img" aria-label="Các khung model tìm được">
          {result.boxes.map((item, index) => {
            const [x0, y0, x1, y1] = item.box
            return (
              <rect key={index} x={x0} y={y0} width={x1 - x0} height={y1 - y0} strokeWidth={stroke}
                style={{ stroke: 'var(--color-son)', fill: 'transparent' }}>
                <title>{item.label}</title>
              </rect>
            )
          })}
        </svg>
      )}
    </div>
  )
}

export function PlaygroundPage() {
  const [files, setFiles] = useState<FileItem[] | null>(null)
  const [fileId, setFileId] = useState('')
  const [model, setModel] = useState<ModelId>('trat-extract')
  const [page, setPage] = useState(0)
  const [view, setView] = useState<View>('fields')
  const [result, setResult] = useState<TryResult | null>(null)
  const [running, setRunning] = useState(false)
  const upload = useRef<HTMLInputElement>(null)

  useEffect(() => {
    api.files().then((list) => {
      setFiles(list)
      if (list[0]) setFileId(list[0].id)
    }).catch((error) => toast.error(error.message))
  }, [])
  useEffect(() => setResult(null), [fileId, model, page])

  const file = files?.find((item) => item.id === fileId)

  function added(saved: FileItem[]) {
    setFiles((list) => [...saved, ...(list ?? [])])
    if (saved[0]) {
      setFileId(saved[0].id)
      setPage(0)
    }
  }

  async function uploadFiles(list: FileList | null) {
    if (!list?.length) return
    try {
      added(await api.upload([...list]))
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      if (upload.current) upload.current.value = ''
    }
  }

  async function run() {
    if (!file) return
    setRunning(true)
    try {
      setResult(await api.tryModel(file.id, model, page))
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setRunning(false)
    }
  }

  if (files === null) return <><PageHeader title="Chạy thử" /><Panel><SkeletonRows /></Panel></>
  if (!files.length) {
    return (
      <>
        <PageHeader title="Chạy thử" />
        <DropZone onUploaded={added} />
      </>
    )
  }

  const timing: ReactNode = result ? result.steps.map((step) => `${step.name} ${seconds(step.seconds)}`).join(', ') : null

  return (
    <>
      <PageHeader title="Chạy thử" />
      <Panel bodyClass="flex flex-wrap items-center gap-3 p-3">
        <Select className="w-72" aria-label="Tệp" value={fileId} onChange={(event) => { setFileId(event.target.value); setPage(0) }}>
          {files.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </Select>
        <label className={buttonClass('outline', 'cursor-pointer')}>
          Tải tệp lên
          <input ref={upload} type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff" multiple hidden onChange={(event) => uploadFiles(event.target.files)} />
        </label>
        <Tabs label="Model" items={MODELS} value={model} onChange={setModel} />
        <span className="flex-1" />
        <Button variant="primary" busy={running} disabled={!file} onClick={run}>{running ? 'Đang chạy' : 'Chạy'}</Button>
      </Panel>

      {file && (
        <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,440px)]">
          <Panel
            title={
              <span className="flex items-center gap-2.5">
                Trang {page + 1}/{file.pages}
                <Badge>{file.has_text ? 'lớp text' : 'bản scan'}</Badge>
              </span>
            }
            action={
              <span className="flex items-center gap-2">
                {timing && <span className="measured text-xs text-muted">{timing}</span>}
                {file.pages > 1 && (
                  <>
                    <Button variant="ghost" className="w-9 px-0!" aria-label="Trang trước" disabled={page === 0} onClick={() => setPage(page - 1)}><ChevronLeft className="size-4" /></Button>
                    <Button variant="ghost" className="w-9 px-0!" aria-label="Trang sau" disabled={page >= file.pages - 1} onClick={() => setPage(page + 1)}><ChevronRight className="size-4" /></Button>
                  </>
                )}
              </span>
            }
            bodyClass="bg-sunken p-4"
          >
            {result ? <Overlay result={result} /> : <img src={pageUrl(file, page)} alt={`Trang ${page + 1}`} className="mx-auto block w-full max-w-[700px] bg-sheet shadow-sm" />}
          </Panel>

          <Panel title={`Kết quả ${model}`} bodyClass="space-y-3 px-4 pt-2 pb-4">
            {running && <SkeletonRows rows={6} columns={2} />}
            {!running && !result && <Empty title="Chưa chạy.">Bấm Chạy để gửi tệp này cho {model}. OCR một trang trên máy chủ mất khoảng 20 giây.</Empty>}
            {!running && result && (
              <>
                <Tabs label="Dạng kết quả" value={view} onChange={setView}
                  items={[{ id: 'fields', name: 'Trường' }, { id: 'json', name: 'JSON' }, { id: 'api', name: 'Gọi API' }]} />
                {view === 'fields' && <Fields result={result} />}
                {view === 'json' && <CodeBlock copy={JSON.stringify(result.output, null, 2)}>{JSON.stringify(result.output, null, 2)}</CodeBlock>}
                {view === 'api' && (
                  <>
                    <p className="text-[13px] font-medium text-ink-2">Request</p>
                    <CodeBlock copy={curl(maskRequest(result.request), false)}>{curl(maskRequest(result.request), true)}</CodeBlock>
                    <button type="button" className="press self-start text-[13px] text-muted underline-offset-4 hover:text-ink hover:underline focus-visible:outline-2 focus-visible:outline-son"
                      onClick={() => navigator.clipboard.writeText(curl(result.request, false)).then(() => toast.success('Đã chép lệnh kèm chữ văn bản'))}>
                      Chép kèm dữ liệu thật
                    </button>
                    <p className="text-[13px] font-medium text-ink-2">Response, {seconds(result.steps.at(-1)?.seconds ?? 0)}</p>
                    <CodeBlock>{JSON.stringify(result.output, null, 2)}</CodeBlock>
                  </>
                )}
              </>
            )}
          </Panel>
        </div>
      )}
    </>
  )
}
