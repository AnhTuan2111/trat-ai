// Trang Model, theo màn Models trong Figma (Flow 2): bên trái bốn thẻ model trat-*, bên phải model đang chọn: mô tả,
// số đo, các bước bên trong và lịch sử phát hành. Phiên bản đọc từ model/releases.json trên máy chủ
// (server/releases.py), thời gian trả lời tính từ request thật trong 7 ngày (bảng api_calls).
import { useState } from 'react'
import { api, type Bench, type ModelId, type ModelInfo } from '../api'
import { ModelCard, ReleaseRow, Stat } from '../components/blocks'
import { Badge, ErrorNote, PageHeader, Panel, SkeletonRows } from '../components/ui'
import { useLoad } from '../useLoad'

export const percent = (pair?: [number, number]) => (pair && pair[1] ? `${Math.round((100 * pair[0]) / pair[1])}%` : '')
export const dateText = (iso: string) => iso.split('-').reverse().join('/')
export const msText = (ms: number | null) =>
  ms == null ? 'chưa có request' : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1).replace('.', ',')} giây`

// điểm tóm tắt của một phiên bản, hiện trên thẻ số đo và cột Điểm của lịch sử phát hành
export function headline(model: ModelId, bench?: Bench): { label: string; value: string; note: string }[] {
  if (!bench) return []
  if (model === 'trat-extract') {
    return [
      { label: 'Số ký hiệu đúng, bản scan', value: percent(bench['after.ocr']?.number), note: `${bench['after.ocr']?.number?.join('/')} bản OCR trong tập test` },
      { label: 'Trích yếu đúng, lớp text', value: percent(bench.qlvb?.summary), note: `${bench.qlvb?.summary?.join('/')} văn bản trong tập test` },
    ]
  }
  if (model === 'trat-classify') {
    return [
      { label: 'Loại văn bản đúng, lớp text', value: percent(bench.qlvb?.type), note: `${bench.qlvb?.type?.join('/')} văn bản trong tập test` },
      { label: 'Loại văn bản đúng, bản scan', value: percent(bench['after.ocr']?.type), note: `${bench['after.ocr']?.type?.join('/')} bản OCR trong tập test` },
    ]
  }
  return []
}

// cột Điểm của lịch sử phát hành: điểm đầu tiên của headline, viết gọn ("số ký hiệu đúng 83%")
function shortScore(model: ModelId, bench?: Bench) {
  const first = headline(model, bench)[0]
  return first ? `${first.label.split(',')[0].toLowerCase()} ${first.value}` : ''
}

function Detail({ model }: { model: ModelInfo }) {
  const active = model.versions.find((v) => v.version === model.active)
  const stats = headline(model.id, active?.bench)
  return (
    <Panel bodyClass="space-y-4 p-5">
      <div className="flex items-center gap-2.5">
        <h2 className="measured text-xl">{model.id}</h2>
        {model.active && <Badge variant="son">{model.active} đang chạy</Badge>}
      </div>
      <p className="text-ink-2">{model.title}.</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <Stat label="Thời gian trả lời trên máy chủ" value={msText(model.median_ms)}
          note={model.calls_7d ? `trung vị ${model.calls_7d} lần gọi trong 7 ngày` : 'chưa có request thật trong 7 ngày'} />
        {stats.map((stat) => <Stat key={stat.label} {...stat} />)}
      </div>
      <h3>Bên trong</h3>
      <ol className="list-decimal space-y-1 pl-5 leading-6 text-ink-2">
        {model.pipeline.map((step) => <li key={step}>{step}</li>)}
      </ol>
      <h3>Lịch sử phát hành</h3>
      {model.versions.length ? (
        <div>
          <ReleaseRow head version="Bản" date="Ngày" notes="Thay đổi" score="Điểm" />
          {model.versions.map((v) => (
            <ReleaseRow key={v.version} version={v.version} date={dateText(v.date)} notes={v.notes}
              score={shortScore(model.id, v.bench)}
              running={v.version === model.active} />
          ))}
        </div>
      ) : (
        <p className="text-muted">Model này chưa phát hành qua scripts/release.py.</p>
      )}
    </Panel>
  )
}

export function ModelsPage() {
  const { data, error, reload } = useLoad(api.models)
  const [selected, setSelected] = useState<ModelId>('trat-extract')
  if (error) return <><PageHeader title="Model" /><Panel><ErrorNote message={error} onRetry={reload} /></Panel></>
  if (!data) return <><PageHeader title="Model" /><Panel><SkeletonRows /></Panel></>
  const current = data.find((m) => m.id === selected) ?? data[0]
  return (
    <>
      <PageHeader title="Model" />
      <div className="grid items-start gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
        <div className="space-y-2.5">
          {data.map((m) => (
            <ModelCard key={m.id} name={m.id} version={m.active} description={m.title}
              meta={m.median_ms == null ? 'chưa có request thật' : `trung vị ${msText(m.median_ms)}`}
              selected={m.id === current.id} onClick={() => setSelected(m.id)} />
          ))}
        </div>
        <Detail model={current} />
      </div>
    </>
  )
}
