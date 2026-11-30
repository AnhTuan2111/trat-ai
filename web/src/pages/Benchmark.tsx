// Trang Benchmark, theo màn Benchmark trong Figma (Flow 3): độ chính xác trên tập test của bản đang chạy so với bản
// trước, theo từng loại chữ đầu vào (điểm do scripts/bench_doc.py chấm, scripts/release.py ghi vào releases.json), và
// thời gian của các request thật trên máy chủ trong 14 ngày (bảng api_calls).
import { useState } from 'react'
import { api, type BenchmarkData, type ModelId } from '../api'
import { ScoreRow, Stat } from '../components/blocks'
import { Empty, ErrorNote, PageHeader, Panel, SkeletonRows, Tabs } from '../components/ui'
import { useLoad } from '../useLoad'
import { msText, percent } from './Models'

const MODELS: { id: ModelId; name: string }[] = [
  { id: 'trat-ocr', name: 'trat-ocr' },
  { id: 'trat-extract', name: 'trat-extract' },
  { id: 'trat-classify', name: 'trat-classify' },
  { id: 'trat-sign-layout', name: 'trat-sign-layout' },
]
// thời gian tối đa hệ thống quản lý văn bản chờ mỗi model, giây
const LIMIT: Record<ModelId, number> = { 'trat-ocr': 90, 'trat-extract': 20, 'trat-classify': 20, 'trat-sign-layout': 60 }
const INPUTS = [
  { id: 'qlvb', name: 'Lớp text', note: 'Loại chữ hệ thống quản lý văn bản gửi sang: văn bản ký số để trống số và ngày trong lớp text, nên hai trường đó thấp.' },
  { id: 'after.text', name: 'Lớp text và ô chữ ký', note: 'Lớp text cộng OCR phần đầu trang, có cả số và ngày trong ô chữ ký.' },
  { id: 'after.ocr', name: 'OCR cả trang', note: 'Bản scan: OCR cả trang đầu và trang cuối, ảnh trang có vẽ ô chữ ký.' },
]
const FIELDS: Record<string, string> = { number: 'Số ký hiệu', date: 'Ngày ban hành', summary: 'Trích yếu', signer: 'Người ký', issuer: 'Cơ quan ban hành', type: 'Loại văn bản' }

function Accuracy({ model, data }: { model: ModelId; data: BenchmarkData }) {
  const [input, setInput] = useState('qlvb')
  const index = data.versions.findIndex((v) => v.version === data.active)
  const active = data.versions[index]
  const previous = data.versions.slice(index + 1).find((v) => v.bench)
  const fields = model === 'trat-classify' ? ['type'] : ['number', 'date', 'summary', 'signer', 'issuer', 'type']
  if (!active?.bench) {
    return <Panel title="Độ chính xác trên tập test"><Empty title="Chưa có số đo cho model này.">Phát hành bằng scripts/release.py kèm --bench để trang này hiện điểm.</Empty></Panel>
  }
  const now = active.bench[input] ?? {}
  const before = previous?.bench?.[input] ?? {}
  const total = Object.values(now)[0]?.[1]
  return (
    <Panel
      title="Độ chính xác trên tập test"
      action={<Tabs label="Chữ đầu vào" items={INPUTS} value={input} onChange={setInput} />}
      bodyClass="space-y-3 px-4 pt-1 pb-4"
    >
      <p className="text-[13px] text-muted">
        {total} {input === 'after.ocr' ? 'bản OCR' : 'văn bản'} chưa từng dùng để train. {INPUTS.find((i) => i.id === input)?.note}
      </p>
      <div>
        <ScoreRow head field="Trường" before={previous?.version ?? 'Bản trước'} after={`${active.version} đang chạy`} raw={`${active.version} đúng`} />
        {fields.map((field) => {
          const up = before[field] && now[field] && now[field][0] / now[field][1] - before[field][0] / before[field][1] >= 0.05
          return <ScoreRow key={field} head={up ? 'up' : undefined} field={FIELDS[field]} before={percent(before[field]) || 'chưa đo'}
            after={percent(now[field])} raw={now[field]?.join('/')} />
        })}
      </div>
    </Panel>
  )
}

function seconds(ms: number) {
  return (ms / 1000).toFixed(1).replace('.', ',')
}

function Live({ model, data }: { model: ModelId; data: BenchmarkData }) {
  const calls = data.calls
  const ok = calls.filter((c) => c[2] === 200).map((c) => c[1]).sort((a, b) => a - b)
  const median = ok.length ? ok[Math.floor((ok.length - 1) / 2)] : null
  const recent = calls.slice(-30)
  const limit = LIMIT[model] * 1000
  return (
    <Panel title="Request thật trên máy chủ" bodyClass="grid gap-4 p-4 lg:grid-cols-[240px_minmax(0,1fr)]">
      <div className="space-y-2.5">
        <Stat label="Số lần gọi" value={calls.length} note={`${model}, 14 ngày gần nhất`} />
        <Stat label="Trung vị" value={msText(median)} note={ok.length ? `lâu nhất ${msText(ok[ok.length - 1])}` : 'chưa có request thành công'} />
        <Stat label="Lỗi" value={`${calls.length - ok.length}/${calls.length}`} note={`${ok.filter((ms) => ms > limit).length} lần quá ${LIMIT[model]} giây`} />
      </div>
      <div className="min-w-0">
        <p className="text-[13px] text-muted">
          Thời gian còn dư so với mức chờ tối đa {LIMIT[model]} giây, {recent.length} lần gọi gần nhất. Cột càng cao càng nhanh, cột đỏ là lỗi hay quá giờ.
        </p>
        {recent.length ? (
          <div className="mt-2 flex h-[280px] items-end gap-3 overflow-x-auto pl-2">
            {recent.map(([ts, ms, status]) => {
              // cột là phần còn dư của mức chờ chứ không phải thời gian chạy, để đọc cùng chiều với bảng độ chính xác:
              // cao là tốt (issue #18)
              const spare = Math.max(0, limit - ms)
              const failed = status !== 200 || ms > limit
              const when = new Date(ts * 1000).toLocaleString('vi-VN')
              return (
                <div key={ts} className="flex shrink-0 flex-col items-center gap-1" title={`${when}: chạy ${seconds(ms)} giây`}>
                  <span className="measured text-xs text-ink-2">{failed ? (status !== 200 ? 'lỗi' : 'quá giờ') : `còn ${seconds(spare)}`}</span>
                  <span className={failed ? 'w-8 rounded bg-son' : 'w-8 rounded bg-ink-2'} style={{ height: failed ? 4 : Math.max(4, (spare / limit) * 240) }} />
                  <span className="text-xs text-muted">{new Date(ts * 1000).toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' })}</span>
                </div>
              )
            })}
          </div>
        ) : (
          <Empty title="Chưa có request thật nào trong 14 ngày." />
        )}
      </div>
    </Panel>
  )
}

export function BenchmarkPage() {
  const [model, setModel] = useState<ModelId>('trat-extract')
  const { data, error, reload } = useLoad(() => api.benchmark(model), [model])
  return (
    <>
      <PageHeader title="Benchmark" />
      <div className="mb-4">
        <Tabs label="Model" items={MODELS} value={model} onChange={setModel} />
      </div>
      {error && <Panel><ErrorNote message={error} onRetry={reload} /></Panel>}
      {!error && !data && <Panel><SkeletonRows /></Panel>}
      {data && (
        <div className="space-y-4">
          <Accuracy key={model} model={model} data={data} />
          <Live model={model} data={data} />
        </div>
      )}
    </>
  )
}
