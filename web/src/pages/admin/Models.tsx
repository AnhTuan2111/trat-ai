// Trang Model (Figma: Flow 13): số liệu, lịch sử lượt gọi, phiên bản của từng model; đổi bản đang chạy, tạm dừng nhận lượt gọi. Số liệu tính từ bảng api_calls,
// phiên bản và điểm từ model/releases.json.
import { ChevronDown, ChevronRight } from 'lucide-react'
import { Fragment, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type ModelInfo, type PeriodId, type Release, type Summary } from '../../api'
import { loaders } from '../../cache'
import { Box, ListRow, Modal, Panel, Stat, Table, Td, Tr } from '../../components/kit'
import { Button, buttonClass, cx, ErrorNote, SkeletonRows } from '../../components/ui'
import { clock, dateText, msText, num, vnDate, when } from '../../lib'
import { GROUPS, MODELS, modelTitle } from '../../models'
import { useLoad } from '../../useLoad'
import { CallDrawer, CallsTab } from './calls'
import { byCalls, CallChart, CallStats, callsText, Frame, Shares, SideGroup, SideRow } from './frame'

type Tab = 'overview' | 'calls' | 'versions'
const NONE: Summary = { calls: 0, errors: 0, rejected: 0, mean_ms: null, p95_ms: null, max_ms: null, last: null }
const share = (v: number) => `${(v * 100).toFixed(1).replace('.', ',').replace(',0', '')}%`
function newer(a: string, b: string) {
  const parts = (v: string) => v.replace(/^v/, '').split('.').map(Number)
  const [x, y] = [parts(a), parts(b)]
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (y[i] ?? 0) - (x[i] ?? 0)
  return 0
}

export function ModelsPage() {
  const { model } = useParams()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const id = MODELS.find((m) => m.id === model)?.id
  const period = (params.get('period') as PeriodId) || 'today'
  const tab = (params.get('tab') as Tab) || 'overview'
  const call = params.get('call') ? Number(params.get('call')) : null
  const set = (changes: Record<string, string | null>) => setParams((old) => {
    const next = new URLSearchParams(old)
    for (const [k, v] of Object.entries(changes)) if (v === null) next.delete(k)
    else next.set(k, v)
    return next
  }, { replace: true })
  const models = useLoad<ModelInfo[]>('models', loaders.models)
  const all = useLoad(`stats:${period}::`, () => api.stats(period), 30000)
  const own = useLoad(`stats:${period}:${id ?? ''}:`, () => api.stats(period, { model: id }), 30000)
  const info = models.data?.find((m) => m.id === id)
  const open = (next: string | null) => navigate(`/models${next ? `/${next}` : ''}${period === 'today' ? '' : `?period=${period}`}`)
  const summary = (m: string) => all.data?.models[m as keyof typeof all.data.models] ?? NONE
  const stats = own.data

  async function pause(on: boolean) {
    try { await api.pauseModel(id!, on); await models.reload(); toast.success(on ? `Đã tạm dừng ${id}` : `${id} nhận gọi trở lại`) } catch (error) { toast.error((error as Error).message) }
  }

  const side = (
    <>
      <SideRow name="Tất cả model" meta={callsText(all.data?.calls ?? 0, period)} current={!id} onClick={() => open(null)} />
      {GROUPS.map((group) => (
        <Fragment key={group.name}>
          <SideGroup>{group.name}</SideGroup>
          {group.models.map((m) => { const x = models.data?.find((y) => y.id === m.id); return <SideRow key={m.id} name={m.title} alert={!!x?.paused} meta={x?.paused ? 'đang tạm dừng' : `${x?.active ? `${x.active}, ` : ''}${callsText(summary(m.id).calls, period)}`} current={m.id === id} onClick={() => open(m.id)} /> })}
        </Fragment>
      ))}
    </>
  )
  const tabs = [{ id: 'overview' as const, name: 'Tổng quan' }, { id: 'calls' as const, name: 'Lượt gọi' }, ...(id ? [{ id: 'versions' as const, name: 'Phiên bản' }] : [])]
  const shownTab = !id && tab === 'versions' ? 'overview' : tab
  return (
    <Frame label="Model" side={side} title={id ? modelTitle(id) : 'Tất cả model'} meta={id ? `${id}${info?.active ? `, ${info.active}` : ''}` : '12 model'} alert={info?.paused ? 'đang tạm dừng' : null}
      period={shownTab === 'versions' ? null : period} onPeriod={(p) => set({ period: p === 'today' ? null : p })} tabs={tabs} tab={shownTab} onTab={(t) => set({ tab: t === 'overview' ? null : t, call: null })}
      actions={id && <><Link to={`/try/${id}`} className={buttonClass('outline', 'sm')}>Chạy thử</Link>{info && !info.paused && <PauseButton id={id} keys={Object.keys(stats?.keys ?? {}).length} onPause={() => pause(true)} />}</>}>
      {shownTab === 'calls' ? <CallsTab period={period} model={id} names={all.data?.names ?? {}} open={call} onOpen={(n) => set({ call: n === null ? null : String(n) })} />
        : shownTab === 'versions' && id ? info ? <Versions info={info} keys={Object.keys(stats?.keys ?? {}).length} onDone={models.reload} /> : <Box><SkeletonRows /></Box>
          : own.error && !stats ? <Box><ErrorNote message={own.error} onRetry={own.reload} /></Box> : !stats ? <Box><SkeletonRows rows={6} /></Box> : (
            <>
              {info?.paused && (
                <Box className="flex flex-wrap items-center gap-6 px-6 py-5">
                  <div className="min-w-[260px] flex-1"><p className="text-base font-semibold">Model đang tạm dừng từ {when(info.paused)}</p><p className="mt-1 text-sm leading-[22px] text-muted-foreground">Lượt gọi mới nhận lỗi 503 kèm lời báo tạm dừng. Các model khác vẫn chạy, và trang Chạy thử vẫn dùng được model này.</p></div>
                  <Button variant="primary" onClick={() => pause(false)}>Cho chạy lại</Button>
                </Box>
              )}
              <CallStats s={stats} period={period} last={id ? undefined : <Stat label="Key đang gọi" value={Object.keys(stats.keys).filter((k) => k !== '?').length} sub={stats.ips ? `từ ${stats.ips} địa chỉ` : ''} />} />
              {id ? (
                <>
                  <CallChart stats={stats} period={period} />
                  <div className="grid items-start gap-5 lg:grid-cols-2">
                    <Shares title="Key nào gọi" rows={byCalls(stats.keys, (k) => stats.names[k] ?? 'key đã xoá')} onPick={(k) => navigate(k === '?' ? '/keys?tab=calls' : `/keys/${k}`)} />
                    <Box><Panel title="Năm lượt chậm nhất" meta={stats.slowest.length ? 'bấm để xem' : 'chưa có lượt nào'}>{stats.slowest.map((s) => <ListRow key={s.id} name={`${period === 'today' ? clock(s.ts, true) : `${dateText(s.ts, false)} ${clock(s.ts)}`}, ${stats.names[s.key_id] ?? 'key đã xoá'}`} value={msText(s.ms)} onClick={() => set({ call: String(s.id) })} />)}</Panel></Box>
                  </div>
                  {call !== null && <CallDrawer id={call} onClose={() => set({ call: null })} />}
                </>
              ) : (
                <>
                  <Box><Table min={900} columns={[{ name: 'Model' }, { name: 'Bản', width: 60 }, { name: 'Lượt gọi', width: 90, right: true }, { name: 'Lỗi', width: 60, right: true }, { name: 'Trung bình', width: 120, right: true }, { name: '95% nhanh hơn', width: 130, right: true }, { name: 'Gọi gần nhất', width: 130, right: true }, { name: 'Trạng thái', width: 130 }]}>
                    {[...MODELS].sort((a, b) => summary(b.id).calls - summary(a.id).calls).map((m) => {
                      const s = summary(m.id)
                      const x = models.data?.find((y) => y.id === m.id)
                      return <Tr key={m.id} onClick={() => open(m.id)}><Td kind="strong">{m.title}</Td><Td kind="muted">{x?.active}</Td><Td kind="mono" right>{num(s.calls)}</Td><Td kind={s.errors ? 'alert' : 'muted'} right>{num(s.errors)}</Td><Td right>{msText(s.mean_ms)}</Td><Td right>{msText(s.p95_ms)}</Td><Td kind="muted" right>{s.last ? when(s.last) : ''}</Td><Td kind={x?.paused ? 'alert' : 'muted'}>{x?.paused ? 'tạm dừng' : 'đang nhận gọi'}</Td></Tr>
                    })}
                  </Table></Box>
                  <CallChart stats={stats} period={period} />
                </>
              )}
            </>
          )}
    </Frame>
  )
}

const callers = (n: number) => (n ? `${n} key đang gọi` : 'Ứng dụng gọi')

function PauseButton({ id, keys, onPause }: { id: string; keys: number; onPause: () => void }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button size="sm" onClick={() => setOpen(true)}>Tạm dừng</Button>
      {open && (
        <Modal title={`Tạm dừng ${id}?`} onClose={() => setOpen(false)} footer={<><Button onClick={() => setOpen(false)}>Để chạy tiếp</Button><Button variant="primary" onClick={() => { setOpen(false); onPause() }}>Tạm dừng</Button></>}>
          <p className="leading-[22px]">{callers(keys)} {id} sẽ nhận lỗi 503 kèm lời báo tạm dừng, tới khi bạn cho chạy lại. Trang Chạy thử vẫn dùng được.</p>
        </Modal>
      )}
    </>
  )
}

// ---------- phiên bản ----------

function Versions({ info, keys, onDone }: { info: ModelInfo; keys: number; onDone: () => Promise<unknown> }) {
  const [asking, setAsking] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState<string | null>(info.active)
  const list = [...info.versions].sort((a, b) => newer(a.version, b.version))
  const now = info.versions.find((v) => v.version === info.active)
  // hai điểm đầu của bản đang chạy làm cột; bản khác không đo điểm ấy thì để trống
  const names = (now?.scores ?? []).slice(0, 2).map((s) => s.name)
  const score = (v: Release, name: string) => { const s = v.scores?.find((x) => x.name === name); return s ? share(s.value) : '' }
  const target = info.versions.find((v) => v.version === asking)
  async function change() {
    setBusy(true)
    try { await api.switchVersion(info.id, asking!); await onDone(); toast.success(`${info.id} đang chạy ${asking}`); setAsking(null) } catch (error) { toast.error((error as Error).message) } finally { setBusy(false) }
  }
  return (
    <>
      <p className="text-sm text-muted-foreground">Điểm đo trên bộ đo riêng của từng model, bấm một bản để xem đo thế nào. Chỉ bản còn tệp trên máy chủ mới cho chạy lại được.</p>
      <Box><Table min={820} columns={[{ name: 'Bản', width: 90 }, { name: 'Ngày', width: 110 }, ...names.map((name) => ({ name, width: 150 })), { name: 'Thay đổi' }, { name: '', width: 180, right: true }]}>
        {list.map((v) => {
          const active = v.version === info.active
          const on = open === v.version
          return (
            <Fragment key={v.version}>
              <Tr on={active} onClick={() => setOpen(on ? null : v.version)}>
                <Td kind="strong"><span className="inline-flex items-center gap-1.5">{on ? <ChevronDown className="size-4" aria-hidden /> : <ChevronRight className="size-4" aria-hidden />}{v.version}</span></Td>
                <Td kind="muted">{vnDate(v.date)}</Td>
                {names.map((n) => <Td key={n}>{score(v, n)}</Td>)}
                <Td kind="muted">{v.notes}</Td>
                <Td right kind={active ? 'alert' : 'muted'}>{active ? 'đang chạy' : v.can_run ? <Button size="sm" onClick={(event) => { event.stopPropagation(); setAsking(v.version) }}>Cho chạy bản này</Button> : v.why}</Td>
              </Tr>
              {on && (
                <tr className="border-b border-border bg-card"><td colSpan={4 + names.length} className="px-5 py-4 pl-[46px]">
                  <p className="max-w-[90ch] text-sm leading-[22px]">{v.notes}</p>
                  {v.scores?.length ? <dl className="mt-3 mb-0 max-w-[90ch]">{v.scores.map((s) => <div key={s.name} className="flex gap-4 border-t border-border py-2 text-[13px]"><dt className="w-64 shrink-0 text-muted-foreground">{s.name}</dt><dd className="m-0 flex gap-4"><span className="measured w-14 shrink-0 font-medium">{share(s.value)}</span><span className="text-muted-foreground">{s.detail}</span></dd></div>)}</dl> : <p className="mt-2 text-[13px] text-muted-foreground">{v.bench ? 'Bản này chấm theo bộ đo cũ, không so được với các bản sau.' : 'Bản này chưa đo điểm.'}</p>}
                </td></tr>
              )}
            </Fragment>
          )
        })}
      </Table></Box>
      <Box><Panel title="Bên trong chạy thế nào" count={`${info.pipeline.length} bước`} defaultOpen={false}><ol className="m-0 list-none space-y-3 px-5 py-4">{info.pipeline.map((step, i) => <li key={i} className="flex gap-3 text-sm leading-[22px]"><span className="step-ring grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold">{i + 1}</span>{step}</li>)}</ol></Panel></Box>
      {target && (
        <Modal title={`Cho chạy lại ${target.version}?`} onClose={() => setAsking(null)} footer={<><Button onClick={() => setAsking(null)}>Giữ {info.active}</Button><Button variant="primary" busy={busy} onClick={change}>Cho chạy {target.version}</Button></>}>
          <p className="leading-[22px]">{callers(keys)} {info.id} sẽ nhận kết quả của {target.version} từ lượt kế tiếp. Trát không phải khởi động lại.</p>
          {names.length > 0 && (
            <div>
              {[['', info.active, target.version], ...names.map((n) => [n, now ? score(now, n) : '', score(target, n) || 'chưa đo'])].map(([a, b, c], i) => <div key={i} className={cx('flex border-b border-border py-2 text-sm', !i && 'font-semibold')}><span className="flex-1 text-muted-foreground">{a}</span><span className="w-24">{b}</span><span className="w-24 font-semibold">{c}</span></div>)}
            </div>
          )}
        </Modal>
      )}
    </>
  )
}
