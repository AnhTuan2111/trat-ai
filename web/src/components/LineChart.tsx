// Biểu đồ đường vẽ bằng SVG cho loss và độ chính xác lúc fine-tune; ít điểm nên không cần thư viện.
// Màu truyền vào là biến CSS (var(--color-ink-2)...), gán qua style vì thuộc tính stroke của SVG không đọc var().
type Series = { name: string; color: string; points: [number, number][]; dashed?: boolean }

export function LineChart({ title, series, height = 220 }: { title: string; series: Series[]; height?: number }) {
  const all = series.flatMap((s) => s.points)
  const width = 560
  const pad = { left: 48, right: 12, top: 12, bottom: 26 }
  if (!all.length) return <div className="grid h-40 place-items-center text-muted">Chưa có số liệu, đợi vài chục vòng đầu.</div>
  const xs = all.map((p) => p[0])
  const ys = all.map((p) => p[1])
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)]
  let [y0, y1] = [Math.min(...ys), Math.max(...ys)]
  if (y0 === y1) [y0, y1] = [y0 - 0.5, y1 + 0.5]
  const sx = (x: number) => pad.left + ((x - x0) / (x1 - x0 || 1)) * (width - pad.left - pad.right)
  const sy = (y: number) => pad.top + (1 - (y - y0) / (y1 - y0)) * (height - pad.top - pad.bottom)
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => y0 + f * (y1 - y0))
  const label = { fill: 'var(--color-muted)', fontFamily: 'var(--font-outlier)' }

  return (
    <figure className="min-w-0">
      <figcaption className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="text-[15px] font-semibold text-ink">{title}</span>
        {series.map((s) => (
          <span key={s.name} className="flex items-center gap-1.5 text-xs text-muted">
            <svg width="18" height="6" aria-hidden>
              <line x1="0" y1="3" x2="18" y2="3" style={{ stroke: s.color }} strokeWidth="2" strokeDasharray={s.dashed ? '4 3' : undefined} />
            </svg>
            {s.name}
          </span>
        ))}
      </figcaption>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full rounded-lg bg-sunken" role="img" aria-label={title}>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={pad.left} x2={width - pad.right} y1={sy(tick)} y2={sy(tick)} style={{ stroke: 'var(--color-line)' }} />
            <text x={pad.left - 6} y={sy(tick) + 4} textAnchor="end" fontSize="10" style={label}>{tick.toFixed(3)}</text>
          </g>
        ))}
        <text x={pad.left} y={height - 6} fontSize="10" style={label}>vòng {x0}</text>
        <text x={width - pad.right} y={height - 6} textAnchor="end" fontSize="10" style={label}>vòng {x1}</text>
        {series.map((s) =>
          s.points.length ? (
            <polyline key={s.name} fill="none" style={{ stroke: s.color }} strokeWidth="2" strokeDasharray={s.dashed ? '5 4' : undefined}
              points={s.points.map((p) => `${sx(p[0])},${sy(p[1])}`).join(' ')} />
          ) : null,
        )}
      </svg>
    </figure>
  )
}
