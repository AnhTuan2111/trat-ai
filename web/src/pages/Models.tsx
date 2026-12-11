// Trang Model, gộp trang Benchmark cũ, theo các màn "Model" trong Figma (issue #39).
// /models: bốn thẻ, mỗi thẻ có thời gian trả lời trung bình 30 ngày, điểm chính trên tập test, đường thời gian 30 lần gọi
// gần nhất. /models/<model>: dải đen có các số lớn và cột tần suất 30 ngày (rê chuột lên cột thì hiện số của ngày đó),
// biểu đồ tốc độ, bảng điểm của các bản đặt cạnh nhau, danh sách phiên bản gập lại được, các bước bên trong.
// Không có hạn chờ: thời gian chờ do bên gọi tự đặt. Số liệu từ bảng api_calls, phiên bản từ model/releases.json.
import { ChevronDown, ChevronRight } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import type { Call, ModelDetail, ModelId, ModelInfo, Release } from '../api'
import { Badge, BrandName, Card, ChipGroup, cx, decimal, ErrorNote, FilterChip, SkeletonRows, Tabs } from '../components/ui'
import { MODELS } from '../models'
import { loaders } from '../cache'
import { useLoad } from '../useLoad'

const DAY = 86400
const pct = (pair?: [number, number]) => (pair && pair[1] ? `${Math.round((100 * pair[0]) / pair[1])}%` : '')
const share = (value: number) => `${(value * 100).toFixed(value >= 0.99 && value < 1 ? 2 : value >= 0.99 ? 0 : 1).replace('.', ',')}%`
const dateText = (iso: string) => iso.split('-').reverse().join('/')
const two = (n: number) => String(n).padStart(2, '0')
const dayMonth = (ts: number) => { const d = new Date(ts * 1000); return `${two(d.getDate())}/${two(d.getMonth() + 1)}` }
const meanSeconds = (calls: Call[]) => {
  const ok = calls.filter((c) => c[2] === 200).map((c) => c[1])
  return ok.length ? decimal(ok.reduce((a, b) => a + b, 0) / ok.length / 1000) : null
}

// so hai số hiệu phiên bản "v3", "v4.1" theo từng phần số
function versionOrder(a: string, b: string) {
  const parts = (v: string) => v.replace(/^v/, '').split('.').map(Number)
  const [x, y] = [parts(a), parts(b)]
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) - (y[i] ?? 0)
  return 0
}

const activeRelease = (m: ModelInfo) => m.versions.find((v) => v.version === m.active)

// điểm chính của bản đang chạy: dòng đầu của scores, hay trường chọn sẵn của bench
function headline(model: ModelId, release?: Release): { label: string; value: string } | null {
  if (release?.scores?.length) return { label: release.scores[0].name, value: share(release.scores[0].value) }
  const bench = release?.bench
  if (!bench) return null
  if (model === 'trat-extract') return { label: 'Số ký hiệu đúng, bản scan', value: pct(bench['after.ocr']?.number) }
  return { label: 'Loại văn bản đúng, lớp text', value: pct(bench.qlvb?.type) }
}

// đo bề rộng một khung để vẽ SVG đúng cỡ (chữ trên trục không bị kéo giãn)
function useWidth<T extends HTMLElement>(initial: number) {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(initial)
  useLayoutEffect(() => {
    if (!ref.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return { ref, width }
}

// ---------- tổng quan ----------

function Spark({ calls, id }: { calls: Call[]; id: string }) {
  const { ref, width } = useWidth<HTMLDivElement>(600)
  const H = 64
  if (calls.length < 2) return <div ref={ref} className="h-16 rounded-lg bg-card" />
  const top = Math.max(...calls.map((c) => c[1])) * 1.15 || 1
  const x = (i: number) => 4 + (i * (width - 8)) / (calls.length - 1)
  const y = (ms: number) => 4 + (H - 8) * (1 - ms / top)
  const points = calls.map((c, i) => [x(i), y(c[2] === 200 ? c[1] : 0)] as const)
  const line = points.map(([px, py], i) => `${i ? 'L' : 'M'}${px.toFixed(1)} ${py.toFixed(1)}`).join(' ')
  const last = points[points.length - 1]
  return (
    <div ref={ref}>
      <svg width={width} height={H} aria-hidden className="overflow-visible">
        <defs>
          <linearGradient id={`fade-${id}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="var(--primary)" stopOpacity="0.32" />
            <stop offset="1" stopColor="var(--primary)" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={`${line} L${last[0]} ${H} L${points[0][0]} ${H} Z`} fill={`url(#fade-${id})`} />
        <path d={line} fill="none" stroke="var(--primary)" strokeWidth={1.5} strokeLinejoin="round" />
        {calls.map((c, i) => c[2] !== 200 && <circle key={i} cx={points[i][0]} cy={points[i][1]} r={3} fill="var(--primary)" />)}
        <circle cx={last[0]} cy={last[1]} r={3.5} fill="var(--primary)" />
      </svg>
    </div>
  )
}

function Overview({ models }: { models: ModelInfo[] }) {
  return (
    <div className="page-enter flex-1 bg-muted px-12 pt-9 pb-12 max-md:px-4 short:pt-6">
      <h1 className="mb-8 short:mb-5">Model</h1>
      <div className="grid gap-6 md:grid-cols-2">
        {models.map((m) => {
          const release = activeRelease(m)
          const head = headline(m.id, release)
          return (
            <Link key={m.id} to={`/models/${m.id}`}
              className="press block rounded-card bg-background p-6 no-underline shadow-e1 hover:shadow-e2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
              <span className="flex items-baseline gap-2.5">
                <BrandName className="text-[30px] leading-9" title={m.title}>{m.id}</BrandName>
                {m.active && <Badge mono>{m.active}</Badge>}
                <span className="flex-1" />
                {release && <span className="measured text-[13px] text-muted-foreground">{dateText(release.date)}</span>}
              </span>
              <span className="mt-4 flex items-end">
                <span className="flex items-baseline gap-1.5">
                  <span className="text-[44px] leading-12 font-semibold">{m.mean_ms == null ? 'chưa có' : decimal(m.mean_ms / 1000)}</span>
                  {m.mean_ms != null && <span className="text-base text-muted-foreground">giây</span>}
                </span>
                <span className="flex-1" />
                {head && <span className="text-[28px] leading-[34px] font-semibold" title={head.label}>{head.value}</span>}
              </span>
              <span className="mt-4 block"><Spark calls={m.recent} id={m.id} /></span>
            </Link>
          )
        })}
      </div>
    </div>
  )
}

// ---------- chi tiết ----------

function Figure({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-[13px] text-hero-muted">{label}</p>
      <p className="mt-1.5 flex items-baseline gap-2">
        <span className="text-[56px] leading-16 font-semibold whitespace-nowrap text-hero-foreground short:text-[40px] short:leading-12">{value}</span>
        {unit && <span className="text-lg text-hero-muted">{unit}</span>}
      </p>
    </div>
  )
}

function DayStrip({ calls }: { calls: Call[] }) {
  const [hover, setHover] = useState<number | null>(null)
  const now = new Date()
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000 - 29 * DAY
  const days = Array.from({ length: 30 }, (_, i) => {
    const lo = start + i * DAY
    const list = calls.filter((c) => c[0] >= lo && c[0] < lo + DAY)
    return { lo, list, bad: list.some((c) => c[2] !== 200) }
  })
  const top = Math.max(1, ...days.map((d) => d.list.length))
  return (
    <div>
      <p className="text-[13px] font-medium text-hero-muted">Tần suất hoạt động 30 ngày qua</p>
      <div className="relative mt-3 flex h-16 items-end gap-1.5 short:mt-2 short:h-10" onPointerLeave={() => setHover(null)}>
        {days.map((d, i) => {
          // cao theo phần trăm của dải (dải thấp lại ở màn thấp), ngày không gọi là vạch 3px
          const h = d.list.length ? `${Math.round(12 + (88 * d.list.length) / top)}%` : 3
          // ngày có gọi là vệt đỏ mờ dần xuống đáy, ngày có lỗi đỏ đặc; rê chuột vào một ngày thì các ngày khác nhạt đi
          const tone = !d.list.length ? 'bg-hero-border' : d.bad ? 'bg-primary' : hover !== null && hover !== i ? 'bg-primary/15' : 'bg-linear-to-b from-primary/80 to-primary/20'
          return (
            <span key={i} className="relative flex h-full flex-1 items-end" onPointerEnter={() => setHover(i)}>
              <span className={cx('w-full rounded-[3px] transition-colors duration-(--dur-micro)', tone)} style={{ height: h }} />
              {hover === i && (
                <span className={cx('tip-in absolute bottom-full z-10 mb-2 rounded-md bg-background px-2.5 py-1.5 text-xs font-medium whitespace-nowrap text-foreground shadow-e3', i > 22 ? 'right-0' : 'left-0')}>
                  {dayMonth(d.lo)}: {d.list.length} lần gọi{d.list.length ? `, trung bình ${meanSeconds(d.list) ?? '0'} giây` : ''}{d.bad ? `, ${d.list.filter((c) => c[2] !== 200).length} lần lỗi` : ''}
                </span>
              )}
            </span>
          )
        })}
      </div>
      <p className="mt-3 flex justify-between text-xs text-hero-muted">
        <span className="measured">{dayMonth(days[0].lo)}</span>
        <span>hôm nay</span>
      </p>
    </div>
  )
}

function Hero({ model }: { model: ModelDetail }) {
  const head = headline(model.id, activeRelease(model))
  const figures = [
    { label: 'Trung bình', value: model.mean_ms == null ? 'chưa có' : decimal(model.mean_ms / 1000), unit: model.mean_ms == null ? undefined : 'giây' },
    { label: 'Lần gọi', value: String(model.calls), unit: 'lần' },
    { label: 'Lỗi', value: String(model.errors), unit: 'lần' },
    ...(head ? [{ label: head.label, value: head.value }] : []),
  ]
  return (
    <section className="bg-linear-to-br from-hero to-hero-raised px-10 pt-10 pb-8 max-md:px-4 short:pt-6 short:pb-5">
      <div className="flex flex-wrap items-center gap-x-10 gap-y-8">
        <div className="flex items-baseline gap-2.5">
          <BrandName as="h1" className="text-[56px] leading-16 text-hero-foreground short:text-[44px] short:leading-[52px]" title={model.title}>{model.id}</BrandName>
          {model.active && <Badge mono>{model.active}</Badge>}
        </div>
        <span className="flex-1" />
        <div className="flex flex-wrap items-center gap-8">
          {figures.map((f, i) => (
            <div key={f.label} className="flex items-center gap-8">
              {i > 0 && <span className="h-[88px] w-px bg-hero-border max-md:hidden short:h-16" aria-hidden />}
              <Figure {...f} />
            </div>
          ))}
        </div>
      </div>
      <div className="mt-11 short:mt-5"><DayStrip calls={model.history} /></div>
    </section>
  )
}

function Latency({ calls }: { calls: Call[] }) {
  const { ref, width } = useWidth<HTMLDivElement>(860)
  const last = calls.slice(-30)
  if (!last.length) return <p className="py-6 text-muted-foreground">Chưa có lần gọi nào trong 30 ngày.</p>
  const H = 240, L = 46, R = 16, T = 16, B = 30
  const slowest = Math.max(...last.map((c) => c[1])) * 1.1 || 1000
  const step = [1000, 2000, 5000, 10000, 15000, 20000, 30000, 60000].find((s) => slowest / s <= 5) ?? 120000
  const top = step * Math.ceil(slowest / step)
  const x = (i: number) => L + (last.length === 1 ? (width - L - R) / 2 : (i * (width - L - R)) / (last.length - 1))
  const y = (ms: number) => T + (H - T - B) * (1 - Math.min(ms, top) / top)
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, k) => k * step)
  const points = last.map((c, i) => [x(i), c[2] === 200 ? y(c[1]) : y(0)] as const)
  const line = points.map(([px, py], i) => `${i ? 'L' : 'M'}${px.toFixed(1)} ${py.toFixed(1)}`).join(' ')
  return (
    <div ref={ref}>
      <svg width={width} height={H} role="img" aria-label={`Thời gian ${last.length} lần gọi gần nhất`} className="overflow-visible">
        <defs>
          <linearGradient id="latency-fade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="var(--primary)" stopOpacity="0.32" />
            <stop offset="1" stopColor="var(--primary)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={width - R} y1={y(v)} y2={y(v)} stroke="var(--border)" />
            <text x={L - 10} y={y(v) + 4} textAnchor="end" className="measured fill-muted-foreground text-[11px]">{v / 1000} s</text>
          </g>
        ))}
        {points.length > 1 && <path d={`${line} L${points[points.length - 1][0]} ${y(0)} L${points[0][0]} ${y(0)} Z`} fill="url(#latency-fade)" />}
        <path d={line} fill="none" stroke="var(--primary)" strokeWidth={2} strokeLinejoin="round" />
        {last.map(([ts], i) => (i === 0 || dayMonth(ts) !== dayMonth(last[i - 1][0])) && (
          <text key={ts} x={x(i)} y={H - 8} textAnchor="middle" className="measured fill-muted-foreground text-[11px]">{dayMonth(ts)}</text>
        ))}
        {last.map(([ts, ms, status], i) => (
          <circle key={ts} cx={points[i][0]} cy={points[i][1]} r={4} strokeWidth={2} fill={status === 200 ? 'var(--background)' : 'var(--primary)'}
            stroke="var(--primary)">
            <title>{`${dayMonth(ts)} ${new Date(ts * 1000).toTimeString().slice(0, 5)}: ${status === 200 ? `${decimal(ms / 1000)} giây` : `lỗi ${status}`}`}</title>
          </circle>
        ))}
      </svg>
    </div>
  )
}

const INPUTS = [{ id: 'qlvb', name: 'Lớp text' }, { id: 'after.text', name: 'Lớp text và ô chữ ký' }, { id: 'after.ocr', name: 'OCR cả trang' }]
const FIELDS: [string, string][] = [['number', 'Số ký hiệu'], ['date', 'Ngày ban hành'], ['summary', 'Trích yếu'], ['signer', 'Người ký'], ['issuer', 'Cơ quan ban hành'], ['type', 'Loại văn bản']]

function Matrix({ model }: { model: ModelDetail }) {
  const [input, setInput] = useState('after.ocr')
  const run = model.active
  const release = activeRelease(model)
  let versions: Release[]
  let rows: { name: string; detail?: string; cells: (string | null)[] }[]
  let tabs = false
  if (release?.scores?.length) {
    versions = model.versions.filter((v) => v.scores?.length).sort((a, b) => versionOrder(a.version, b.version))
    rows = release.scores.map((s) => ({
      name: s.name,
      detail: s.detail,
      cells: versions.map((v) => {
        const hit = v.scores!.find((x) => x.name === s.name)
        return hit ? share(hit.value) : null
      }),
    }))
  } else if (release?.bench) {
    tabs = true
    versions = model.versions.filter((v) => v.bench).sort((a, b) => versionOrder(a.version, b.version))
    const now = release.bench[input] ?? {}
    rows = FIELDS.filter(([key]) => key in now).map(([key, name]) => ({
      name,
      detail: now[key] ? `${now[key][0]}/${now[key][1]} đúng ở bản đang chạy` : undefined,
      cells: versions.map((v) => (v.bench?.[input]?.[key] ? pct(v.bench[input][key]) : null)),
    }))
  } else {
    return <p className="text-muted-foreground">Bản đang chạy chưa có số đo trên tập test.</p>
  }
  // nhiều bản thì chỉ hiện 4 bản mới nhất, cột bản đang chạy luôn ở đó
  const keep = versions.map((_, i) => i >= versions.length - 4)
  return (
    <>
      {tabs && <Tabs label="Chữ đầu vào" items={INPUTS} value={input} onChange={setInput} className="-mt-2 mb-2" />}
      <div className="overflow-x-auto">
        {/* cột bản đang chạy khoanh viền đỏ cả cột, không tô nền (Figma: bảng Độ chính xác). Bảng tách viền
            (border-separate) để góc viền bo được, nên đường kẻ hàng đặt trên từng ô chứ không trên tr. */}
        <table className="w-full border-separate border-spacing-0 text-sm">
          <thead>
            <tr className="text-xs text-muted-foreground">
              <th className="border-b border-border py-2.5 pl-3 text-left font-medium">{tabs ? 'Trường' : 'Phép đo'}</th>
              {versions.map((v, i) => keep[i] && (
                <th key={v.version} className={cx('w-26 border-b border-border py-2.5 text-center font-medium',
                  v.version === run && 'rounded-t-lg border-x-[1.5px] border-t-[1.5px] border-x-primary border-t-primary text-primary')}>
                  {v.version}{v.version === run ? ' đang chạy' : ''}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, r) => (
              <tr key={row.name}>
                <td className="border-b border-border py-3 pl-3 font-medium" title={row.detail}>{row.name}</td>
                {row.cells.map((cell, i) => keep[i] && (
                  <td key={i} className={cx('measured border-b border-border text-center',
                    versions[i].version === run && 'border-x-[1.5px] border-x-primary font-bold text-primary',
                    versions[i].version === run && r === rows.length - 1 && 'rounded-b-lg border-b-[1.5px] border-b-primary',
                    cell === null && 'font-sans text-xs text-muted-foreground')}>
                    {cell ?? 'chưa đo'}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function Versions({ model }: { model: ModelDetail }) {
  // mọi phiên bản, mới nhất ở trên; bản mới nhất mở sẵn ghi chú, các bản còn lại thu gọn
  const sorted = [...model.versions].sort((a, b) => versionOrder(b.version, a.version))
  const [open, setOpen] = useState<Set<string>>(() => new Set(sorted.length ? [sorted[0].version] : []))
  const shown = sorted
  const toggle = (v: string) => setOpen((set) => { const next = new Set(set); if (next.has(v)) next.delete(v); else next.add(v); return next })
  return (
    <div>
      {shown.map((v, i) => {
        const running = v.version === model.active
        const expanded = open.has(v.version)
        return (
          <div key={v.version} className="flex gap-3.5">
            <span className="flex w-3 shrink-0 flex-col items-center gap-1 pt-1.5" aria-hidden>
              <span className={cx('size-3 rounded-full', running ? 'bg-primary' : 'border-2 border-input bg-background')} />
              {i < shown.length - 1 && <span className="w-0.5 flex-1 bg-border" />}
            </span>
            <div className="min-w-0 flex-1 pb-3">
              <button type="button" onClick={() => toggle(v.version)} aria-expanded={expanded}
                className="flex h-6 w-full items-center gap-2.5 rounded text-left focus-visible:outline-2 focus-visible:outline-primary">
                <span className="measured text-sm font-bold">{v.version}</span>
                <span className="measured text-xs text-muted-foreground">{dateText(v.date)}</span>
                <span className="flex-1" />
                {running && <Badge>đang chạy</Badge>}
                {expanded ? <ChevronDown className="size-4 text-muted-foreground" aria-hidden /> : <ChevronRight className="size-4 text-muted-foreground" aria-hidden />}
              </button>
              {expanded && <p className="mt-1 text-[13px] leading-5">{v.notes}</p>}
            </div>
          </div>
        )
      })}
    </div>
  )
}

function Detail({ id, models }: { id: ModelId; models: ModelInfo[] }) {
  const navigate = useNavigate()
  const { data, error, reload } = useLoad(`model:${id}`, () => loaders.model(id))
  return (
    <>
      <ChipGroup value={id} className="page-enter flex h-14 shrink-0 items-center gap-2 overflow-x-auto border-b border-border px-10 max-md:px-4">
        <Link to="/models" className="text-sm font-medium text-muted-foreground no-underline hover:text-foreground">Model</Link>
        <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        {MODELS.map((m) => (
          <FilterChip key={m.id} mono label={m.id} count={models.find((x) => x.id === m.id)?.active ?? undefined} active={m.id === id} onClick={() => navigate(`/models/${m.id}`)} />
        ))}
      </ChipGroup>
      {error && <ErrorNote message={error} onRetry={reload} />}
      {!error && !data && <SkeletonRows rows={6} />}
      {data && (
        // khoá theo model của dữ liệu đã về, nên đổi model thì phần dưới hiện lên lại khi số liệu mới tới
        <div key={data.id} className="page-enter flex flex-1 flex-col">
          <Hero model={data} />
          <div className="grid flex-1 items-start gap-6 bg-muted px-10 pt-8 pb-12 max-md:px-4 short:pt-5 lg:grid-cols-[minmax(0,1fr)_400px]">
            <div className="grid min-w-0 gap-6">
              <Card className="p-6">
                <h2 className="mb-3">Tốc độ 30 lần gọi gần nhất</h2>
                <Latency calls={data.history} />
              </Card>
              <Card className="p-6">
                <h2 className="mb-4">Độ chính xác qua các bản</h2>
                <Matrix model={data} />
              </Card>
            </div>
            <div className="grid min-w-0 gap-6">
              <Card className="p-6">
                <h2 className="mb-4">Phiên bản</h2>
                <Versions key={data.id} model={data} />
              </Card>
            </div>
          </div>
        </div>
      )}
    </>
  )
}

export function ModelsPage() {
  const { model } = useParams()
  const { data, error, reload } = useLoad('models', loaders.models)
  // để trong ngoặc nhọn: Chrome mới cho scrollTo trả về Promise, trả Promise ra khỏi effect thì React coi là hàm dọn
  // dẹp và văng lỗi khi rời trang
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [model])
  const id = MODELS.find((m) => m.id === model)?.id
  // trang chi tiết tự tải số liệu của nó, danh sách model chỉ để ghi phiên bản trên chip, nên không chờ danh sách về
  if (id) return <Detail id={id} models={data ?? []} />
  if (error) return <ErrorNote message={error} onRetry={reload} />
  if (!data) return <SkeletonRows rows={6} />
  return <Overview models={data} />
}
