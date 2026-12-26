// Khung chung của trang Model và trang API key (Figma: Flow 13, 14): cột trái chọn model hay key, bên phải là các tab. Biểu đồ, thanh so lượng, thẻ số liệu dùng chung.
import type { ReactNode } from 'react'
import type { PeriodId, Stats, Summary } from '../../api'
import { Box, Segment, Stat } from '../../components/kit'
import { cx, Tabs } from '../../components/ui'
import { clock, dateText, msText, num } from '../../lib'

export const PERIODS: { id: PeriodId; name: string }[] = [{ id: 'today', name: 'Hôm nay' }, { id: '7d', name: '7 ngày' }, { id: '30d', name: '30 ngày' }]
export const SINCE: Record<PeriodId, string> = { today: 'từ 0 giờ hôm nay', '7d': '7 ngày gần đây', '30d': '30 ngày gần đây' }
export const callsText = (n: number, period: PeriodId) => `${num(n)} lượt ${period === 'today' ? 'hôm nay' : `${period === '7d' ? '7' : '30'} ngày`}`

export function SideRow({ name, meta, current, onClick, alert }: { name: string; meta: string; current: boolean; onClick: () => void; alert?: boolean }) {
  return (
    <button type="button" aria-current={current ? 'true' : undefined} onClick={onClick}
      className={cx('block w-full rounded-lg px-2.5 py-[7px] text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary', current ? 'bg-muted' : 'hover:bg-card')}>
      <span className={cx('block truncate text-[13px] leading-5', current ? 'font-semibold' : 'font-medium')}>{name}</span>
      <span className={cx('block truncate text-xs', alert ? 'font-medium text-primary' : 'text-muted-foreground')}>{meta}</span>
    </button>
  )
}
export const SideGroup = ({ children }: { children: ReactNode }) => <p className="px-2.5 pt-2.5 pb-1 text-xs font-medium text-muted-foreground">{children}</p>

export function Frame<T extends string>({ side, label, title, meta, alert, period, onPeriod, actions, tabs, tab, onTab, children }: {
  side: ReactNode; label: string; title: string; meta?: string; alert?: string | null
  // null: tab này không theo khoảng thời gian
  period: PeriodId | null; onPeriod: (period: PeriodId) => void; actions?: ReactNode
  tabs: { id: T; name: string }[]; tab: T; onTab: (tab: T) => void; children: ReactNode
}) {
  return (
    <div className="flex min-h-0 flex-1 max-lg:flex-col lg:h-[calc(100dvh-var(--topbar))] lg:flex-none">
      <aside aria-label={label} className="w-[264px] shrink-0 overflow-y-auto border-r border-border bg-background p-3 max-lg:max-h-60 max-lg:w-full max-lg:border-r-0 max-lg:border-b">{side}</aside>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-background">
        <header className="flex min-h-[60px] shrink-0 flex-wrap items-center gap-x-2.5 gap-y-2 px-5 py-2">
          <h1 className="text-[15px] leading-6">{title}</h1>
          {meta && <span className="measured text-[13px] text-muted-foreground">{meta}</span>}
          {alert && <span className="rounded-full border border-primary px-2 text-xs leading-[18px] font-medium text-primary">{alert}</span>}
          <span className="flex-1" />
          {period && <Segment label="Khoảng thời gian" value={period} onChange={onPeriod} items={PERIODS} />}
          {actions}
        </header>
        <Tabs label="Phần" items={tabs} value={tab} onChange={onTab} className="shrink-0 border-b border-border px-3" />
        <div className="min-h-0 flex-1 overflow-y-auto bg-muted"><div className="mx-auto max-w-[1240px] space-y-5 px-8 pt-6 pb-16 max-lg:px-4">{children}</div></div>
      </div>
    </div>
  )
}

export const StatRow = ({ children }: { children: ReactNode }) => <div className="grid grid-cols-4 gap-4 max-xl:grid-cols-2">{children}</div>

// bốn số đầu trang của một model hay của mọi model
export function CallStats({ s, period, last }: { s: Stats; period: PeriodId; last?: ReactNode }) {
  const bad = s.errors + s.rejected
  return (
    <StatRow>
      <Stat label="Lượt gọi" value={num(s.calls)} sub={SINCE[period]} />
      <Stat label="Lỗi" value={num(s.errors)} sub={!s.calls ? '' : bad ? s.rejected ? `thêm ${num(s.rejected)} lượt bị từ chối` : `${((100 * s.errors) / s.calls).toFixed(1).replace('.', ',')}% số lượt` : 'không lượt nào hỏng'} />
      <Stat label="Trung bình" value={msText(s.mean_ms) || 'chưa có'} sub="mỗi lượt" />
      {last ?? <Stat label="95% lượt nhanh hơn" value={msText(s.p95_ms) || 'chưa có'} sub={s.max_ms ? `lâu nhất ${msText(s.max_ms)}` : ''} />}
    </StatRow>
  )
}

// Lượt gọi theo giờ hay theo ngày: một màu mực, chỉ ghi số ở cột cao nhất, rê chuột thì hiện số của cột; cột có lượt hỏng thêm chấm đỏ
export function CallChart({ stats, period, title = 'Lượt gọi' }: { stats: Stats; period: PeriodId; title?: string }) {
  const { buckets } = stats
  const peak = Math.max(...buckets.map((b) => b.calls), 1)
  const top = buckets.findIndex((b) => b.calls === peak)
  const bad = buckets.some((b) => b.bad)
  const hour = period === 'today'
  const every = hour ? 3 : period === '7d' ? 1 : 5
  return (
    <Box className="px-5 pt-4 pb-3">
      <div className="flex items-center gap-3"><h2 className="flex-1 text-[15px] leading-[22px]">{title} theo {hour ? 'giờ' : 'ngày'}</h2>{bad && <span className="flex items-center gap-1.5 text-[13px] text-muted-foreground"><span className="size-2 rounded-full bg-primary" />có lượt hỏng hay bị từ chối</span>}</div>
      <div className="mt-2 flex h-[170px]" role="img" aria-label={`${num(stats.calls)} lượt, nhiều nhất ${num(peak)} lượt`}>
        {buckets.map((b, i) => {
          const name = hour ? `${clock(b.ts)} tới ${clock(b.ts + 3600)}` : dateText(b.ts)
          return (
            <div key={b.ts} title={`${name}\n${num(b.calls)} lượt${b.bad ? `, ${num(b.bad)} không xong` : ''}`} className="group flex min-w-0 flex-1 flex-col items-center">
              <div className="relative flex w-full flex-1 flex-col items-center justify-end border-b border-border pt-6">
                {b.bad > 0 && <span className="absolute top-0 size-2 rounded-full bg-primary" />}
                {i === top && stats.calls > 0 && <span className="mb-1 text-xs">{num(b.calls)}</span>}
                {b.calls > 0 && <span className="w-[calc(100%-8px)] max-w-6 rounded-t bg-foreground transition-opacity duration-(--dur-micro) group-hover:opacity-70" style={{ height: `max(3px, ${(100 * b.calls) / peak}%)` }} />}
              </div>
              <span className="h-6 pt-1.5 text-xs whitespace-nowrap text-muted-foreground">{i % every === 0 ? (hour ? `${i} giờ` : dateText(b.ts, false)) : ''}</span>
            </div>
          )
        })}
      </div>
    </Box>
  )
}

export function Shares({ title, rows, onPick }: { title: string; rows: { id: string; name: string; n: number }[]; onPick?: (id: string) => void }) {
  const peak = Math.max(...rows.map((r) => r.n), 1)
  return (
    <Box className="px-5 py-4">
      <h2 className="mb-1.5 text-[15px] leading-[22px]">{title}</h2>
      {!rows.length && <p className="py-3 text-sm text-muted-foreground">Chưa có lượt nào trong khoảng này.</p>}
      {rows.map((r) => {
        const body = <><span className="min-w-0 flex-1 truncate text-sm">{r.name}</span><span className="h-2.5 w-[200px] max-sm:w-20"><span className="block h-full rounded bg-foreground" style={{ width: `max(3px, ${(100 * r.n) / peak}%)` }} /></span><span className="measured w-14 text-right text-[13px] font-medium">{num(r.n)}</span></>
        return onPick ? <button key={r.id} type="button" onClick={() => onPick(r.id)} className="-mx-2 flex w-[calc(100%+16px)] items-center gap-3.5 rounded-md px-2 py-[7px] text-left hover:bg-card focus-visible:outline-2 focus-visible:outline-primary">{body}</button> : <div key={r.id} className="flex items-center gap-3.5 py-[7px]">{body}</div>
      })}
    </Box>
  )
}

export const byCalls = (of: Record<string, Summary>, name: (id: string) => string) => Object.entries(of).map(([id, s]) => ({ id, name: name(id), n: s.calls })).filter((r) => r.n).sort((a, b) => b.n - a.n)
