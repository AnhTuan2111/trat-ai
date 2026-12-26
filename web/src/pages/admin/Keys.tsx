// Trang API key (Figma: Flow 14): ai đang gọi Trát, gọi bao nhiêu, được gọi gì. Tạo, đặt quyền và giới hạn, tạm khoá, đổi, thu hồi key.
import { Copy, Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type ApiKey, type KeyChange, type KeyList, type ModelId, type PeriodId } from '../../api'
import { loaders } from '../../cache'
import { copyText } from '../../components/Json'
import { CodeBlock } from '../../components/blocks'
import { Affix, Box, Chip, Group, Modal, Select, SettingRow, Stat, Table, Td, Toggle, Tr } from '../../components/kit'
import { Button, ErrorNote, IconButton, SkeletonRows } from '../../components/ui'
import { clock, dateText, msText, num, when } from '../../lib'
import { MODELS, modelTitle } from '../../models'
import { useLoad } from '../../useLoad'
import { CallsTab } from './calls'
import { byCalls, CallChart, callsText, Frame, Shares, SideGroup, SideRow, SINCE, StatRow } from './frame'

type Tab = 'overview' | 'calls' | 'rights'
const DAY = 86400
const nowSeconds = () => Date.now() / 1000
const soon = (key: ApiKey) => !!key.expires && key.expires > nowSeconds() && key.expires < nowSeconds() + 7 * DAY
const dead = (key: ApiKey) => !!key.expires && key.expires <= nowSeconds()
const stateOf = (key: ApiKey) => (key.paused ? 'đang tạm khoá' : dead(key) ? 'đã hết hạn' : null)

export function KeysPage() {
  const { key: id } = useParams()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const period = (params.get('period') as PeriodId) || 'today'
  const tab = (params.get('tab') as Tab) || 'overview'
  const call = params.get('call') ? Number(params.get('call')) : null
  const set = (changes: Record<string, string | null>) => setParams((old) => {
    const next = new URLSearchParams(old)
    for (const [k, v] of Object.entries(changes)) if (v === null) next.delete(k)
    else next.set(k, v)
    return next
  }, { replace: true })
  const load = useLoad<KeyList>('keys', loaders.keys)
  const all = useLoad(`stats:${period}::`, () => api.stats(period), 30000)
  const month = useLoad('stats:30d::', () => api.stats('30d'))
  const own = useLoad(`stats:${period}::${id ?? ''}`, () => api.stats(period, { key: id }), 30000)
  const [creating, setCreating] = useState(false)
  const [made, setMade] = useState<{ name: string; raw: string; model: ModelId; rotated?: boolean } | null>(null)
  const keys = load.data?.keys ?? []
  const key = keys.find((k) => k.id === id)
  const server = load.data?.server
  const open = (next: string | null) => navigate(`/keys${next ? `/${next}` : ''}${period === 'today' ? '' : `?period=${period}`}`)
  const count = (k: string) => all.data?.keys[k]?.calls ?? 0
  const meta = (k: string, last: number | null) => (count(k) ? callsText(count(k), period) : last ? `gọi lần cuối ${when(last)}` : 'chưa gọi lần nào')
  const stats = own.data
  const isEnv = id === 'env'
  const known = !id || isEnv || !!key

  async function change(next: KeyChange, said?: string) {
    try { await api.changeKey(id!, next); await load.reload(); if (said) toast.success(said) } catch (error) { toast.error((error as Error).message) }
  }

  const side = (
    <>
      <Button className="mb-2 w-full" onClick={() => setCreating(true)}><Plus className="size-4" aria-hidden />Tạo key</Button>
      <SideRow name="Mọi key" meta={callsText(all.data?.calls ?? 0, period)} current={!id} onClick={() => open(null)} />
      <SideGroup>Đang dùng</SideGroup>
      {server?.enabled && <SideRow name={server.name} meta={meta('env', server.last_used)} current={isEnv} onClick={() => open('env')} />}
      {keys.map((k) => <SideRow key={k.id} name={k.name} alert={!!stateOf(k)} meta={stateOf(k) ?? meta(k.id, k.last_used)} current={k.id === id} onClick={() => open(k.id)} />)}
    </>
  )
  const total = keys.length + (server?.enabled ? 1 : 0)
  const tabs = [{ id: 'overview' as const, name: 'Tổng quan' }, { id: 'calls' as const, name: 'Lượt gọi' }, ...(key ? [{ id: 'rights' as const, name: 'Quyền và giới hạn' }] : [])]
  const shown = tab === 'rights' && !key ? 'overview' : tab

  let body: React.ReactNode
  if (load.error && !load.data) body = <Box><ErrorNote message={load.error} onRetry={load.reload} /></Box>
  else if (!load.data) body = <Box><SkeletonRows /></Box>
  else if (!known) body = <Box className="px-6 py-12 text-center"><p className="text-lg font-semibold">Không có key này</p><p className="mt-1 text-muted-foreground">Key đã thu hồi hay địa chỉ sai. Lịch sử của key đã thu hồi vẫn xem được ở tab Lượt gọi của Mọi key.</p></Box>
  else if (shown === 'calls') body = <CallsTab period={period} keyId={id} names={all.data?.names ?? {}} open={call} onOpen={(n) => set({ call: n === null ? null : String(n) })} />
  else if (shown === 'rights' && key) body = <Rights key={`${key.id}:${key.name}`} item={key} onChange={change} used={count(key.id)} onRotated={(raw) => { load.reload(); setMade({ name: key.name, raw, model: key.models?.[0] ?? 'trat-extract', rotated: true }) }} onRevoked={() => { load.reload(); open(null) }} />
  else if (!stats) body = <Box><SkeletonRows rows={6} /></Box>
  else if (id) {
    const facts: [string, string][] = [['Key', key?.prefix ?? 'biến TRAT_API_TOKEN của máy chủ'], ...(key ? [['Tạo ngày', dateText(key.created)] as [string, string]] : []), ['Gọi từ', stats.ips ? `${stats.ips} địa chỉ` : 'chưa ghi'], ['Gọi gần nhất', stats.last ? `${period === 'today' ? '' : `${dateText(stats.last, false)} `}${clock(stats.last, true)}` : key?.last_used ? when(key.last_used) : 'chưa gọi'], ['Trung bình mỗi lượt', msText(stats.mean_ms) || 'chưa có'], ['Hết hạn', key?.expires ? dateText(key.expires) : 'không']]
    const limit = key?.daily_limit
    body = (
      <>
        <StatRow><Stat label="Lượt gọi" value={num(stats.calls)} sub={SINCE[period]} /><Stat label="Bị từ chối" value={num(stats.rejected)} sub="hết lượt, không đủ quyền, gửi sai" /><Stat label="Lỗi của Trát" value={num(stats.errors)} sub={stats.calls && !stats.errors ? 'không lượt nào hỏng' : ''} /><Stat label="Trung bình" value={msText(stats.mean_ms) || 'chưa có'} sub="mỗi lượt" /></StatRow>
        {key && limit && (
          <Box className="space-y-2.5 px-5 py-4">
            <p className="flex text-[15px] font-semibold"><span className="flex-1">Đã dùng hôm nay</span><span className="text-sm font-medium">{num(key.used_today)} trên {num(limit)} lượt</span></p>
            <div className="h-2.5 rounded-full bg-muted"><div className={`h-full rounded-full ${key.used_today >= limit ? 'bg-primary' : 'bg-foreground'}`} style={{ width: `${Math.min(100, (100 * key.used_today) / limit)}%` }} /></div>
            <p className="text-[13px] text-muted-foreground">{key.used_today >= limit ? 'Đã hết lượt, Trát từ chối tới 0 giờ.' : `Đủ ${num(limit)} lượt thì Trát từ chối tới 0 giờ hôm sau.`}</p>
          </Box>
        )}
        <CallChart stats={stats} period={period} />
        <div className="grid items-start gap-5 lg:grid-cols-2">
          <Shares title="Gọi model nào" rows={byCalls(stats.models as never, modelTitle)} onPick={(m) => navigate(`/models/${m}`)} />
          <Box className="px-5 py-4"><h2 className="text-[15px] leading-[22px]">Key này</h2><dl className="m-0">{facts.map(([k, v]) => <div key={k} className="flex gap-4 border-b border-border py-2.5 text-sm last:border-b-0"><dt className="flex-1 text-muted-foreground">{k}</dt><dd className="measured m-0 text-[13px] font-medium">{v}</dd></div>)}</dl></Box>
        </div>
      </>
    )
  } else {
    const expiring = keys.filter(soon)
    const row = (k: string, name: string, prefix: string, limit: string, last: number | null, expires: string, alert = false) => {
      const s = all.data?.keys[k]
      return <Tr key={k} onClick={() => open(k)}><Td kind="strong">{name}</Td><Td kind="mono">{prefix}</Td><Td kind="mono" right>{num(s?.calls ?? 0)}</Td><Td kind="muted" right>{limit}</Td><Td right>{num(month.data?.keys[k]?.calls ?? 0)}</Td><Td kind={s?.errors ? 'alert' : 'muted'} right>{num(s?.errors ?? 0)}</Td><Td kind="muted" right>{last ? when(last) : 'chưa gọi'}</Td><Td kind={alert ? 'alert' : 'muted'}>{expires}</Td></Tr>
    }
    body = (
      <>
        <StatRow>
          <Stat label="Lượt gọi" value={num(stats.calls)} sub={SINCE[period]} />
          <Stat label="Bị từ chối" value={num(stats.rejected)} sub="sai key, hết lượt, gửi sai" />
          <Stat label="Key đang gọi" value={Object.keys(stats.keys).filter((k) => k !== '?').length} sub={`trên ${total} key`} />
          <Stat label="Sắp hết hạn" value={expiring.length} sub={expiring[0] ? `${expiring[0].name}, ${dateText(expiring[0].expires!, false)}` : 'trong 7 ngày tới'} />
        </StatRow>
        <Box>
          {total ? (
            <Table min={940} columns={[{ name: 'Tên' }, { name: 'Key', width: 160 }, { name: period === 'today' ? 'Hôm nay' : period === '7d' ? '7 ngày' : 'Lượt', width: 90, right: true }, { name: 'Giới hạn ngày', width: 130, right: true }, { name: '30 ngày', width: 90, right: true }, { name: 'Lỗi', width: 60, right: true }, { name: 'Gọi gần nhất', width: 120, right: true }, { name: 'Tình trạng', width: 140 }]}>
              {server?.enabled && row('env', server.name, server.prefix, 'không giới hạn', server.last_used, 'đang dùng')}
              {keys.map((k) => row(k.id, k.name, k.prefix, k.daily_limit ? num(k.daily_limit) : 'không giới hạn', k.last_used, stateOf(k) ?? (k.expires ? `hết hạn ${dateText(k.expires)}` : 'đang dùng'), !!stateOf(k) || soon(k)))}
            </Table>
          ) : <div className="px-6 py-10"><p className="font-semibold">Chưa có key nào</p><p className="mt-1 mb-4 text-muted-foreground">Mỗi ứng dụng gọi Trát nên có một key riêng, để xem được ứng dụng nào gọi bao nhiêu và thu hồi riêng từng cái.</p><Button variant="primary" onClick={() => setCreating(true)}>Tạo key đầu tiên</Button></div>}
        </Box>
        <CallChart stats={stats} period={period} title="Lượt gọi của mọi key" />
      </>
    )
  }

  return (
    <>
      <Frame label="API key" side={side} title={id ? key?.name ?? (isEnv ? server?.name ?? '' : 'Không rõ') : 'Mọi key'} meta={id ? key?.prefix ?? (isEnv ? server?.prefix : '') : `${total} key`} alert={key && stateOf(key)}
        period={shown === 'rights' ? null : period} onPeriod={(p) => set({ period: p === 'today' ? null : p })} tabs={tabs} tab={shown} onTab={(t) => set({ tab: t === 'overview' ? null : t, call: null })}
        actions={key && <Button size="sm" onClick={() => change({ paused: !key.paused }, key.paused ? 'Key dùng lại được' : 'Đã tạm khoá key')}>{key.paused ? 'Mở khoá' : 'Tạm khoá'}</Button>}>
        {body}
      </Frame>
      {creating && <CreateKey onClose={() => setCreating(false)} onMade={(name, raw, model) => { setCreating(false); setMade({ name, raw, model }); load.reload() }} />}
      {made && <NewKey {...made} onClose={() => setMade(null)} />}
    </>
  )
}

// ---------- phần nhập dùng ở cả hộp Tạo key lẫn tab Quyền và giới hạn ----------

function ModelChips({ value, onChange }: { value: ModelId[]; onChange: (models: ModelId[]) => void }) {
  return <div className="flex flex-wrap gap-2">{MODELS.map((m) => <Chip key={m.id} on={value.includes(m.id)} onClick={() => onChange(value.includes(m.id) ? value.filter((x) => x !== m.id) : [...value, m.id])}>{m.title}</Chip>)}</div>
}
const ALL_MODELS = MODELS.map((m) => m.id)
const modelsSent = (list: ModelId[]) => (list.length === ALL_MODELS.length ? null : list)

type Expiry = 'none' | '30' | '90' | '365' | 'keep'
const EXPIRIES: { id: Expiry; name: string }[] = [{ id: 'none', name: 'Không hết hạn' }, { id: '30', name: 'Sau 30 ngày' }, { id: '90', name: 'Sau 90 ngày' }, { id: '365', name: 'Sau 1 năm' }]
const expiresAt = (e: Expiry) => (e === 'none' ? null : nowSeconds() + Number(e) * DAY)

function CreateKey({ onClose, onMade }: { onClose: () => void; onMade: (name: string, key: string, model: ModelId) => void }) {
  const [name, setName] = useState('')
  const [models, setModels] = useState<ModelId[]>(ALL_MODELS)
  const [limit, setLimit] = useState('')
  const [expiry, setExpiry] = useState<Expiry>('none')
  const [busy, setBusy] = useState(false)
  async function create() {
    setBusy(true)
    try {
      const made = await api.createKey({ name, models: modelsSent(models), daily_limit: limit ? Number(limit) : null, expires: expiresAt(expiry) })
      onMade(made.name, made.key, models[0])
    } catch (error) { toast.error((error as Error).message); setBusy(false) }
  }
  return (
    <Modal title="Tạo key" width={600} onClose={onClose} footer={<><Button onClick={onClose}>Thôi</Button><Button variant="primary" busy={busy} disabled={!name.trim() || !models.length} onClick={create}>Tạo key</Button></>}>
      <Group label="Tên"><input autoFocus aria-label="Tên" className="input" placeholder="Tên ứng dụng sẽ gọi, ví dụ Ứng dụng quét hồ sơ" value={name} onChange={(event) => setName(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && name.trim() && models.length) create() }} /></Group>
      <Group label="Được gọi model nào" action={<Button size="sm" variant="ghost" onClick={() => setModels(models.length === ALL_MODELS.length ? [] : ALL_MODELS)}>{models.length === ALL_MODELS.length ? 'Bỏ hết' : 'Chọn hết'}</Button>}><ModelChips value={models} onChange={setModels} /></Group>
      <div className="grid gap-4 sm:grid-cols-2">
        <Group label="Giới hạn mỗi ngày"><Affix numeric label="Giới hạn mỗi ngày" suffix="lượt" placeholder="không giới hạn" value={limit} onChange={setLimit} /></Group>
        <Group label="Hết hạn"><Select label="Hết hạn" className="w-full" value={expiry} onChange={setExpiry} options={EXPIRIES} /></Group>
      </div>
    </Modal>
  )
}

function NewKey({ name, raw, model, rotated, onClose }: { name: string; raw: string; model: ModelId; rotated?: boolean; onClose: () => void }) {
  const curl = `curl ${window.location.origin}/v1/models \\\n  -H "Authorization: Bearer ${raw}"`
  return (
    <Modal title={rotated ? `Key mới của ${name}` : `Đã tạo key ${name}`} width={560} onClose={onClose} footer={<Button variant="primary" onClick={onClose}>Đã chép, đóng</Button>}>
      <p className="leading-[22px]">Chép key này ngay. Trát chỉ lưu bản băm, đóng hộp này là không xem lại được.{rotated && ' Key cũ còn dùng được 24 giờ.'}</p>
      <div className="flex items-center gap-2 rounded-lg border border-primary py-1.5 pr-1.5 pl-3.5"><span className="measured min-w-0 flex-1 text-sm font-medium [overflow-wrap:anywhere]">{raw}</span><IconButton label="Chép key" onClick={() => copyText(raw, 'Đã chép key')}><Copy className="size-4" aria-hidden /></IconButton></div>
      <Group label={`Gọi thử, xem key dùng được chưa`}><CodeBlock small copy={curl}>{curl}</CodeBlock></Group>
      <p className="text-[13px] text-muted-foreground">Cách gọi từng model nằm ở <Link to={`/docs/${model}`}>trang Docs</Link>.</p>
    </Modal>
  )
}

function Rights({ item, onChange, used, onRotated, onRevoked }: { item: ApiKey; onChange: (change: KeyChange, said?: string) => Promise<void>; used: number; onRotated: (key: string) => void; onRevoked: () => void }) {
  const [name, setName] = useState(item.name)
  const [models, setModels] = useState<ModelId[]>(item.models ?? ALL_MODELS)
  const [limit, setLimit] = useState(item.daily_limit ? String(item.daily_limit) : '')
  const [expiry, setExpiry] = useState<Expiry>(item.expires ? 'keep' : 'none')
  const [ips, setIps] = useState(item.ips?.join(', ') ?? '')
  const [busy, setBusy] = useState(false)
  const [dialog, setDialog] = useState<'rotate' | 'revoke' | null>(null)
  const [typed, setTyped] = useState('')
  const list = ips.split(/[,;\s]+/).filter(Boolean)
  const next: KeyChange = {}
  if (name.trim() && name.trim() !== item.name) next.name = name.trim()
  if (JSON.stringify([...models].sort()) !== JSON.stringify([...(item.models ?? ALL_MODELS)].sort())) next.models = modelsSent(models)
  if ((limit ? Number(limit) : null) !== item.daily_limit) next.daily_limit = limit ? Number(limit) : null
  if (expiry !== (item.expires ? 'keep' : 'none')) next.expires = expiresAt(expiry)
  if (list.join() !== (item.ips ?? []).join()) next.ips = list.length ? list : null
  const dirty = Object.keys(next).length > 0

  async function save() {
    setBusy(true)
    await onChange(next, 'Đã lưu, áp dụng từ lượt gọi kế tiếp')
    if ('expires' in next) setExpiry(next.expires ? 'keep' : 'none')
    setBusy(false)
  }
  async function rotate() {
    setBusy(true)
    try { const made = await api.rotateKey(item.id); setDialog(null); onRotated(made.key) } catch (error) { toast.error((error as Error).message) } finally { setBusy(false) }
  }
  async function revoke() {
    setBusy(true)
    try { await api.revokeKey(item.id); toast.success(`Đã thu hồi key ${item.name}`); onRevoked() } catch (error) { toast.error((error as Error).message); setBusy(false) }
  }
  return (
    <>
      <Box>
        <SettingRow title="Tên"><input aria-label="Tên key" className="input w-[280px]" value={name} onChange={(event) => setName(event.target.value)} /></SettingRow>
        <div className="space-y-2.5 border-b border-border px-5 py-4"><p className="flex text-sm font-semibold"><span className="flex-1">Được gọi model nào</span><span className="text-[13px] font-normal text-muted-foreground">{models.length} trên {ALL_MODELS.length}</span></p><ModelChips value={models} onChange={setModels} />{!models.length && <p className="text-[13px] font-medium text-primary">Chọn ít nhất một model. Muốn chặn hẳn thì bấm Tạm khoá.</p>}</div>
        <SettingRow title="Giới hạn mỗi ngày" sub="Đủ số thì từ chối tới 0 giờ hôm sau; bỏ trống là không giới hạn"><Affix numeric label="Giới hạn mỗi ngày" className="w-[200px]" suffix="lượt" placeholder="không giới hạn" value={limit} onChange={setLimit} /></SettingRow>
        <SettingRow title="Hết hạn" sub="Còn 7 ngày thì trang Mọi key báo sắp hết hạn"><Select label="Hết hạn" className="w-[200px]" value={expiry} onChange={setExpiry} options={[...(item.expires ? [{ id: 'keep' as const, name: `Ngày ${dateText(item.expires)}` }] : []), ...EXPIRIES]} /></SettingRow>
        <SettingRow title="Chỉ nhận từ địa chỉ" sub="Một hay nhiều địa chỉ, dải địa chỉ, cách nhau bằng dấu phẩy; bỏ trống thì nhận từ mọi nơi"><input aria-label="Chỉ nhận từ địa chỉ" className="input measured w-[280px] text-[13px]" placeholder="10.0.0.0/8, 192.168.1.20" value={ips} onChange={(event) => setIps(event.target.value)} /></SettingRow>
        <div className="flex justify-end gap-2 px-5 py-3.5"><Button disabled={!dirty || !models.length} busy={busy && dirty} variant="primary" onClick={save}>Lưu</Button></div>
      </Box>
      <Box><SettingRow title="Lưu nội dung lượt gọi" sub="Request và response giữ 7 ngày rồi tự xoá, ảnh thì không giữ. Văn bản mật thì nên tắt."><Toggle label="Lưu nội dung lượt gọi" on={item.keep_content} onChange={(on) => onChange({ keep_content: on }, on ? 'Từ lượt gọi sau Trát giữ lại nội dung' : 'Đã tắt lưu nội dung')} /></SettingRow></Box>
      <Box>
        <SettingRow title="Đổi key" sub={item.old_until && item.old_until > nowSeconds() ? `Key cũ còn dùng được tới ${dateText(item.old_until)} ${clock(item.old_until)}` : 'Tạo chuỗi key mới, key cũ còn dùng được 24 giờ để kịp thay'}><Button onClick={() => setDialog('rotate')}>Đổi key</Button></SettingRow>
        <SettingRow title="Thu hồi" sub="Ngừng nhận ngay, không khôi phục được; lịch sử lượt gọi vẫn còn"><Button variant="danger" onClick={() => { setTyped(''); setDialog('revoke') }}>Thu hồi</Button></SettingRow>
      </Box>
      {dialog === 'rotate' && <Modal title={`Đổi key ${item.name}?`} onClose={() => setDialog(null)} footer={<><Button onClick={() => setDialog(null)}>Thôi</Button><Button variant="primary" busy={busy} onClick={rotate}>Đổi key</Button></>}><p className="leading-[22px]">Trát tạo chuỗi key mới và chỉ hiện một lần. Ứng dụng đang dùng key cũ còn 24 giờ để thay, sau đó key cũ bị từ chối.</p></Modal>}
      {dialog === 'revoke' && (
        <Modal title={`Thu hồi key ${item.name}?`} onClose={() => setDialog(null)} footer={<><Button onClick={() => setDialog(null)}>Giữ lại</Button>{!item.paused && <Button onClick={() => { setDialog(null); onChange({ paused: true }, 'Đã tạm khoá key') }}>Tạm khoá thôi</Button>}<Button variant="primary" busy={busy} disabled={typed.trim() !== item.name} onClick={revoke}>Thu hồi</Button></>}>
          <p className="leading-[22px]">{used ? `Hôm nay key này đã gọi ${num(used)} lượt${item.last_used ? `, lần gần nhất lúc ${clock(item.last_used)}` : ''}. ` : ''}Thu hồi xong, ứng dụng đang dùng nó sẽ bị từ chối ngay.</p>
          <Group label="Gõ tên key để chắc là không nhầm"><input autoFocus aria-label="Tên key" className="input" placeholder={item.name} value={typed} onChange={(event) => setTyped(event.target.value)} /></Group>
        </Modal>
      )}
    </>
  )
}
