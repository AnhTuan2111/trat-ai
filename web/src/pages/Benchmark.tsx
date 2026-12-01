// Trang Benchmark, theo màn Benchmark trong Figma (Flow 3): độ chính xác trên tập test của bản đang chạy so với bản
// trước, theo từng loại chữ đầu vào (điểm do scripts/bench_doc.py chấm, scripts/release.py ghi vào releases.json), và
// thời gian của các request thật trên máy chủ trong 14 ngày (bảng api_calls).
import { useLayoutEffect, useRef, useState } from 'react'
import { api, type BenchmarkData, type ModelId, type Release } from '../api'
import { ScoreRow } from '../components/blocks'
import { cx, Empty, ErrorNote, PageHeader, Panel, SkeletonRows, Tabs } from '../components/ui'
import { useLoad } from '../useLoad'
import { percent } from './Models'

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

// so hai số hiệu phiên bản "v3", "v4.1" theo từng phần số
function versionOrder(a: string, b: string) {
  const parts = (v: string) => v.replace(/^v/, '').split('.').map(Number)
  const [x, y] = [parts(a), parts(b)]
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) - (y[i] ?? 0)
  }
  return 0
}

const share = (value: number) => `${(value * 100).toFixed(value >= 0.99 ? 2 : 1).replace('.', ',')}%`

// điểm theo dòng (scores trong releases.json) cho trat-ocr, trat-classify; so với bản trước gần nhất có scores
function ScoreList({ active, previous }: { active: Release; previous?: Release }) {
  const before = new Map((previous?.scores ?? []).map((s) => [s.name, s.value]))
  return (
    <Panel title="Độ chính xác trên tập test" bodyClass="px-4 pt-1 pb-4">
      <ScoreRow head field="Phép đo" before={previous?.version ?? 'Bản trước'} after={`${active.version} đang chạy`} raw="" />
      {active.scores!.map((s) => {
        const old = before.get(s.name)
        const up = old !== undefined && s.value - old >= 0.05
        return (
          <ScoreRow key={s.name} head={up ? 'up' : undefined} raw=""
            field={<><span className="block">{s.name}</span><span className="block text-xs text-muted">{s.detail}</span></>}
            before={old === undefined ? 'chưa đo' : share(old)} after={share(s.value)} />
        )
      })}
    </Panel>
  )
}

function Accuracy({ model, data }: { model: ModelId; data: BenchmarkData }) {
  const [input, setInput] = useState('qlvb')
  const index = data.versions.findIndex((v) => v.version === data.active)
  const active = data.versions[index]
  if (active?.scores?.length) {
    // bản trước là bản có scores và số hiệu lớn nhất còn nhỏ hơn bản đang chạy; không dựa vào thứ tự ngày, vì nhiều bản
    // phát hành cùng ngày
    const older = data.versions.filter((v) => v.scores?.length && versionOrder(v.version, active.version) < 0)
    const previous = older.sort((a, b) => versionOrder(b.version, a.version))[0]
    return <ScoreList active={active} previous={previous} />
  }
  const previous = data.versions.slice(index + 1).find((v) => v.bench)
  const fields = model === 'trat-classify' ? ['type'] : ['number', 'date', 'summary', 'signer', 'issuer', 'type']
  if (!active?.bench) {
    return (
      <Panel title="Độ chính xác trên tập test">
        {model === 'trat-sign-layout'
          ? <Empty title="Chưa có tập test có đáp án vị trí ký.">Model này chạy bằng luật bố cục; cần một bộ văn bản có ghi sẵn dòng số, dòng ngày, khối ký đúng mới đo được.</Empty>
          : <Empty title="Chưa có số đo cho bản đang chạy.">Phát hành bằng scripts/release.py kèm --bench hay --scores để trang này hiện điểm.</Empty>}
      </Panel>
    )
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

// percentile theo thứ hạng gần nhất trên các lần gọi thành công, ms
function percentile(sorted: number[], q: number) {
  return sorted[Math.min(sorted.length - 1, Math.max(0, Math.ceil(q * sorted.length) - 1))]
}

const pad = (n: number) => String(n).padStart(2, '0')
const day = (ts: number) => { const d = new Date(ts * 1000); return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}` }
const dayTime = (ts: number) => { const d = new Date(ts * 1000); return `${day(ts)} ${pad(d.getHours())}:${pad(d.getMinutes())}` }

// Đường thời gian các lần gọi dưới vạch hạn chờ (issue #18): thời gian thấp là tốt, nên vẽ đường chạy dưới một vạch
// ngưỡng như các công cụ đo độ trễ, không vẽ cột đứng. Điểm đang chọn dùng chung với bảng bên dưới.
function Timeline({ calls, limit, active, onActive }: {
  calls: [number, number, number][]
  limit: number
  active: number
  onActive: (i: number) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(800)
  useLayoutEffect(() => {
    if (!box.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(box.current)
    return () => observer.disconnect()
  }, [])
  const H = 250, L = 46, R = 70, T = 22, B = 30
  const top = limit * 1.2
  const x = (i: number) => L + (calls.length === 1 ? (width - L - R) / 2 : (i * (width - L - R)) / (calls.length - 1))
  const y = (ms: number) => T + (H - T - B) * (1 - Math.min(ms, top) / top)
  const step = limit <= 20000 ? 5000 : limit <= 60000 ? 15000 : 30000
  const ticks = Array.from({ length: Math.floor(limit / step) + 1 }, (_, k) => k * step)
  // lần gọi lỗi không có thời gian chạy thật: chấm nằm ở đáy, đường chỉ nối các lần thành công
  const points = calls.map(([, ms, status], i) => [x(i), status === 200 ? y(ms) : y(0)] as const)
  const okPoints = points.filter((_, i) => calls[i][2] === 200)
  const line = okPoints.map(([px, py], i) => `${i ? 'L' : 'M'}${px.toFixed(1)} ${py.toFixed(1)}`).join(' ')
  const pick = (clientX: number) => {
    const rect = box.current!.getBoundingClientRect()
    const px = clientX - rect.left
    let best = 0
    points.forEach(([p], i) => { if (Math.abs(p - px) < Math.abs(points[best][0] - px)) best = i })
    onActive(best)
  }
  const shown = active >= 0 ? calls[active] : null
  return (
    <div ref={box} className="relative -mx-2 mt-3" onPointerMove={(e) => pick(e.clientX)} onPointerLeave={() => onActive(-1)}>
      <svg width={width} height={H} role="img" aria-label={`Thời gian ${calls.length} lần gọi, hạn chờ ${limit / 1000} giây`} className="block overflow-visible">
        <defs>
          <linearGradient id="speed-fade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="var(--color-ink-2)" stopOpacity="0.24" />
            <stop offset="1" stopColor="var(--color-ink-2)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={width - R} y1={y(v)} y2={y(v)} className="stroke-line" strokeOpacity={0.45} />
            <text x={L - 10} y={y(v) + 4} textAnchor="end" className="measured fill-muted text-[11px]">{v / 1000} s</text>
          </g>
        ))}
        <rect x={L} y={y(top)} width={width - L - R} height={y(limit) - y(top)} rx={4} className="fill-son-soft" opacity={0.6} />
        <line x1={L} x2={width - R} y1={y(limit)} y2={y(limit)} className="stroke-son" strokeWidth={1.5} />
        <text x={width - R + 10} y={y(limit) + 4} className="measured fill-son text-[11px] font-medium">hạn {limit / 1000} s</text>
        {okPoints.length > 1 && (
          <>
            <path d={`${line} L${okPoints[okPoints.length - 1][0]} ${y(0)} L${okPoints[0][0]} ${y(0)} Z`} fill="url(#speed-fade)" />
            <path d={line} fill="none" className="stroke-ink-2" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          </>
        )}
        {calls.map(([ts], i) => (i === 0 || day(ts) !== day(calls[i - 1][0])) && (
          <text key={ts} x={x(i)} y={H - 8} textAnchor="middle" className="measured fill-muted text-[11px]">{day(ts)}</text>
        ))}
        {active >= 0 && <line x1={points[active][0]} x2={points[active][0]} y1={T} y2={y(0)} className="stroke-line" />}
        {calls.map(([ts, ms, status], i) => {
          const bad = status !== 200 || ms > limit
          return (
            <circle key={ts} cx={points[i][0]} cy={points[i][1]} r={i === active ? 6 : 4} strokeWidth={2}
              className={cx(bad ? 'stroke-son' : 'stroke-ink-2', i === active ? (bad ? 'fill-son' : 'fill-ink-2') : 'fill-surface')} />
          )
        })}
      </svg>
      {shown && (
        <div className={cx('pointer-events-none absolute -translate-x-1/2 whitespace-nowrap rounded-xl bg-surface px-3 py-2 text-[13px] shadow-sm',
          points[active][1] < 100 ? 'translate-y-4' : '-translate-y-[110%]')}
          style={{ left: points[active][0], top: points[active][1] + (points[active][1] < 100 ? 0 : -8) }}>
          <span className="block text-muted">{dayTime(shown[0])}</span>
          <b className="block text-[17px] font-semibold text-ink">{shown[2] === 200 ? `${seconds(shown[1])} giây` : `Lỗi ${shown[2]}`}</b>
          {shown[2] === 200 && <span className="block text-muted">dùng {Math.round((shown[1] / limit) * 100)}% hạn chờ</span>}
        </div>
      )}
    </div>
  )
}

function Live({ model, data }: { model: ModelId; data: BenchmarkData }) {
  const [active, setActive] = useState(-1)
  const calls = data.calls.slice(-30)
  const limit = LIMIT[model] * 1000
  const ok = data.calls.filter((c) => c[2] === 200).map((c) => c[1]).sort((a, b) => a - b)
  const failed = data.calls.length - ok.length
  const within = ok.filter((ms) => ms <= limit).length
  const legend = (
    <span className="flex items-center gap-2 text-[13px] text-muted">
      <i className="h-0.5 w-[18px] rounded-sm bg-son" />hạn chờ {LIMIT[model]} giây
    </span>
  )
  if (!data.calls.length) {
    return (
      <Panel title="Tốc độ trên máy chủ" action={legend}>
        <Empty title="Chưa có lần gọi nào trong 14 ngày.">Chọn {model} cho một tác vụ trong hệ thống quản lý văn bản, số liệu sẽ hiện ở đây.</Empty>
      </Panel>
    )
  }
  const p50 = ok.length ? percentile(ok, 0.5) : null
  const p95 = ok.length ? percentile(ok, 0.95) : null
  return (
    <Panel title="Tốc độ trên máy chủ" action={legend} bodyClass="px-4 pb-2">
      <div className="mt-4 mb-2 flex flex-wrap items-end justify-between gap-8">
        <div className="flex flex-wrap items-baseline gap-4">
          <strong className="text-[52px] leading-none font-semibold tracking-[-0.03em] tabular-nums">
            {p50 === null ? 'chưa có' : seconds(p50)}
            {p50 !== null && <small className="ml-1 text-xl font-medium tracking-normal text-muted">giây</small>}
          </strong>
          {p50 !== null && (
            <p className="max-w-[44ch] text-[15px] text-balance text-muted">
              là thời gian trung vị, {p50 <= limit
                ? <b className="font-semibold text-ink">nhanh hơn hạn chờ {seconds(limit - p50)} giây</b>
                : <b className="font-semibold text-son">chậm hơn hạn chờ {seconds(p50 - limit)} giây</b>}
            </p>
          )}
        </div>
        <dl className="m-0 flex flex-wrap gap-9">
          <div className="grid gap-0.5"><dt className="text-[13px] text-muted">p95</dt><dd className={cx('text-[22px] font-semibold tabular-nums', p95 !== null && p95 > limit && 'text-son')}>{p95 === null ? 'chưa có' : `${seconds(p95)} giây`}</dd></div>
          <div className="grid gap-0.5"><dt className="text-[13px] text-muted">Đúng hạn</dt><dd className={cx('text-[22px] font-semibold tabular-nums', within < data.calls.length && 'text-son')}>{within}/{data.calls.length}</dd></div>
          <div className="grid gap-0.5"><dt className="text-[13px] text-muted">Lỗi</dt><dd className={cx('text-[22px] font-semibold tabular-nums', failed > 0 && 'text-son')}>{failed}</dd></div>
        </dl>
      </div>
      <Timeline calls={calls} limit={limit} active={active} onActive={setActive} />
      <table className="mt-4 w-full border-collapse text-sm">
        <caption className="pb-2 text-left text-[13px] text-muted">{calls.length} lần gọi gần nhất</caption>
        <thead>
          <tr className="border-b border-line text-left text-[13px] text-muted">
            <th className="py-2 pl-3 font-normal">Lúc</th>
            <th className="py-2 pr-7 text-right font-normal">Thời gian</th>
            <th className="py-2 font-normal">Phần hạn chờ đã dùng</th>
          </tr>
        </thead>
        <tbody>
          {calls.map((call, i) => [call, i] as const).reverse().map(([[ts, ms, status], i]) => {
            const share = ms / limit
            const bad = status !== 200 || share > 1
            return (
              <tr key={ts} tabIndex={0} onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(-1)}
                onFocus={() => setActive(i)} onBlur={() => setActive(-1)}
                className={cx('border-b border-line/40 transition-colors duration-[var(--dur-micro)] last:border-0', i === active && 'bg-line/25')}>
                <td className="rounded-l-lg py-2 pl-3">{dayTime(ts)}</td>
                <td className="py-2 pr-7 text-right tabular-nums">{status === 200 ? `${seconds(ms)} giây` : `lỗi ${status}`}</td>
                <td className="rounded-r-lg py-2">
                  <div className="flex items-center gap-3">
                    <div className="relative h-1.5 w-56 overflow-hidden rounded-full bg-sunken max-sm:w-20">
                      <i className={cx('absolute inset-0 origin-left rounded-full', bad ? 'bg-son' : 'bg-ink-2')}
                        style={{ transform: `scaleX(${status === 200 ? Math.min(1, share).toFixed(3) : 0})` }} />
                    </div>
                    <span className={cx('min-w-[3.5ch] text-[13px]', bad ? 'text-son' : 'text-muted')}>
                      {status !== 200 ? 'lỗi' : share > 1 ? 'quá hạn' : `${Math.round(share * 100)}%`}
                    </span>
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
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
