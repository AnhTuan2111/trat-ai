// Lịch sử lượt gọi và khung chi tiết một lượt, dùng ở cả trang Model lẫn trang API key (Figma: Calls, One call). Trang Model đã lọc sẵn theo model, trang API key theo key,
// nên cột đang lọc không lặp lại trong bảng.
import { Copy, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api, callsCsv, type CallDetail, type CallFilter, type CallRow, type PeriodId } from '../../api'
import { copyText, Json } from '../../components/Json'
import { Box, Select, Stepper, Table, Td, Tr, type Column } from '../../components/kit'
import { Button, buttonClass, ErrorNote, IconButton, SkeletonRows, Spinner } from '../../components/ui'
import { clock, cut, dateText, isToday, msText, num } from '../../lib'
import { modelMeta, modelTitle, MODELS } from '../../models'
import { useLoad } from '../../useLoad'

const WHY: Record<number, string> = { 400: 'gửi sai', 401: 'sai key', 403: 'key không có quyền', 429: 'hết lượt trong ngày', 500: 'Trát gặp lỗi', 502: 'model không trả lời', 503: 'model tạm dừng' }
export const outcome = (row: { status: number }) => (row.status === 200 ? 'xong' : WHY[row.status] ?? `lỗi ${row.status}`)
const RESULTS = [{ id: 'all', name: 'Mọi kết quả' }, { id: 'ok', name: 'Xong' }, { id: 'error', name: 'Lỗi' }, { id: 'rejected', name: 'Bị từ chối' }] as const
const SLOWER = [{ id: '0', name: 'Mọi thời gian chạy' }, { id: '5000', name: 'Trên 5 giây' }, { id: '15000', name: 'Trên 15 giây' }, { id: '60000', name: 'Trên 1 phút' }]

export function CallsTab({ period, model, keyId, names, open, onOpen }: { period: PeriodId; model?: string; keyId?: string; names: Record<string, string>; open: number | null; onOpen: (id: number | null) => void }) {
  const [pick, setPick] = useState({ model: 'all', key: 'all', status: 'all', slower: '0' })
  const [page, setPage] = useState(0)
  const change = (next: Partial<typeof pick>) => { setPick({ ...pick, ...next }); setPage(0) }
  const scope = `${period}:${model}:${keyId}`
  const [last, setLast] = useState(scope)
  if (last !== scope) { setLast(scope); setPage(0) }
  const filter: CallFilter = { period, model: model ?? (pick.model === 'all' ? undefined : pick.model), key: keyId ?? (pick.key === 'all' ? undefined : pick.key), status: pick.status === 'all' ? undefined : pick.status, slower: Number(pick.slower) || undefined, page }
  const { data, error, reload } = useLoad(`calls:${JSON.stringify(filter)}`, () => api.calls(filter), 15000)
  const rows = data?.rows ?? []
  const today = rows.every((r) => isToday(r.ts))
  const columns: Column[] = [{ name: 'Lúc', width: today ? 96 : 164 }, ...(model ? [] : [{ name: 'Model' }]), ...(keyId ? [] : [{ name: 'Key' }]), { name: 'Bản', width: 60 }, { name: 'Gọi từ', width: 130 }, { name: 'Thời gian', width: 120 }, { name: 'Kết quả', width: 180 }, { name: 'Mã', width: 90, right: true }]
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / (data?.size ?? 50)))
  return (
    <>
      <div className="flex flex-wrap items-center gap-2.5">
        {!keyId && <Select size="sm" label="Key" value={pick.key} onChange={(key) => change({ key })} options={[{ id: 'all', name: 'Mọi key' }, ...Object.entries(names).map(([id, name]) => ({ id, name }))]} />}
        {!model && <Select size="sm" label="Model" value={pick.model} onChange={(m) => change({ model: m })} options={[{ id: 'all', name: 'Mọi model' }, ...MODELS.map((m) => ({ id: m.id as string, name: m.title }))]} />}
        <Select size="sm" label="Kết quả" value={pick.status} onChange={(status) => change({ status })} options={[...RESULTS]} />
        <Select size="sm" label="Thời gian chạy" value={pick.slower} onChange={(slower) => change({ slower })} options={SLOWER} />
        <span className="flex-1" />
        <span className="text-sm text-muted-foreground">{data ? `${num(data.total)} lượt` : ''}</span>
        <a href={callsCsv(filter)} download aria-disabled={!data?.total || undefined} className={buttonClass('outline', 'sm')}>Tải bảng</a>
      </div>
      <Box>
        {error && !data ? <ErrorNote message={error} onRetry={reload} /> : !data ? <SkeletonRows rows={8} columns={5} /> : !rows.length ? <p className="px-5 py-12 text-center text-muted-foreground">Không có lượt gọi nào khớp.</p> : (
          <Table min={860} columns={columns}>
            {rows.map((r: CallRow) => (
              <Tr key={r.id} on={open === r.id} onClick={() => onOpen(r.id)}>
                <Td kind="mono">{today ? clock(r.ts, true) : `${dateText(r.ts, false)} ${clock(r.ts, true)}`}</Td>
                {!model && <Td>{r.model ? modelTitle(r.model) : 'không rõ'}</Td>}
                {!keyId && <Td title={r.note ?? undefined}>{names[r.key_id] ?? data.names[r.key_id] ?? 'key đã xoá'}{r.key_id === '?' && r.note ? `, ${r.note}` : ''}</Td>}
                <Td kind="muted">{r.version}</Td>
                <Td kind="muted">{r.ip}</Td>
                <Td>{r.status === 200 || r.ms >= 50 ? msText(r.ms) : ''}</Td>
                <Td kind={r.status === 200 ? 'muted' : 'alert'} title={r.note ?? undefined}>{outcome(r)}</Td>
                <Td kind="muted" right>#{r.id}</Td>
              </Tr>
            ))}
          </Table>
        )}
      </Box>
      {data && data.total > data.size && (
        <div className="flex items-center gap-2 text-[13px] text-muted-foreground"><span className="flex-1">{num(page * data.size + 1)} đến {num(page * data.size + rows.length)} trong {num(data.total)}</span><Stepper page={page} pages={pages} onChange={setPage} /></div>
      )}
      {open !== null && <CallDrawer id={open} onClose={() => onOpen(null)} />}
    </>
  )
}

function tryData(call: CallDetail): Record<string, unknown> | null {
  // lấy lại phần giữa hai thẻ của request đã lưu, để mở thành một mục trong Chạy thử
  try {
    const messages = JSON.parse(call.request ?? '') as { messages?: { role: string; content: unknown }[] }
    if (call.model === 'trat-chat') return { messages: (messages.messages ?? []).filter((m) => m.role !== 'system') }
    const content = messages.messages?.findLast((m) => m.role === 'user')?.content
    const text = typeof content === 'string' ? content : (content as { type: string; text?: string }[]).map((p) => p.text ?? '').join('')
    return JSON.parse(text.match(/<du_lieu>([\s\S]*)<\/du_lieu>/)![1]) as Record<string, unknown>
  } catch { return null }
}

export function CallDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()
  const { data, error } = useLoad(`call:${id}`, () => api.call(id))
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    box.current?.focus()
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    document.addEventListener('keydown', escape)
    return () => { document.removeEventListener('keydown', escape); before?.focus?.() }
    // chỉ chạy lúc mở
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const kept = data?.request ? tryData(data) : null
  const canTry = data && kept && modelMeta(data.model)?.kind === 'data'
  async function openTry() {
    try {
      const made = await api.addInput(data!.model as never, `Lượt gọi #${id}`, kept!)
      navigate(`/try/${data!.model}/${made.id}`)
    } catch (problem) { toast.error((problem as Error).message) }
  }
  const facts: [string, string][] = data ? [['Lúc', `${dateText(data.ts)}, ${clock(data.ts, true)}`], ['Model', data.model ? modelTitle(data.model) : 'không rõ'], ['Key', data.key], ['Gọi từ', data.ip ?? 'không ghi'], ['Bản', data.version ?? 'không ghi'], ['Thời gian', msText(data.ms)], ['Kết quả', outcome(data)]] : []
  const code = (title: string, text: string) => {
    let value: unknown = text
    try { value = JSON.parse(text) } catch { /* bản lưu bị cắt vì quá dài thì hiện nguyên chữ */ }
    return (
      <section>
        <div className="flex items-center"><h3 className="flex-1 text-[13px]">{title}</h3><IconButton label={`Chép ${title.toLowerCase()}`} onClick={() => copyText(text)}><Copy className="size-4" aria-hidden /></IconButton></div>
        <div className="mt-1 max-h-[38vh] overflow-auto rounded-lg bg-card px-3.5 py-3"><Json value={value} /></div>
      </section>
    )
  }
  return (
    <>
      <div className="fixed inset-0 top-(--topbar) z-(--z-sticky-nav)" onClick={onClose} aria-hidden />
      <div ref={box} role="dialog" aria-label={`Lượt gọi #${id}`} tabIndex={-1} className="tip-in fixed top-(--topbar) right-0 bottom-0 z-(--z-sticky-nav) flex w-[min(620px,100vw)] flex-col bg-background shadow-e3 outline-none">
        <header className="flex shrink-0 items-center gap-3 border-b border-border py-3.5 pr-3.5 pl-6"><h2 className="flex-1">Lượt gọi #{id}</h2><IconButton label="Đóng" onClick={onClose}><X className="size-4" aria-hidden /></IconButton></header>
        {error ? <ErrorNote message={error} /> : !data ? <div className="grid flex-1 place-items-center"><Spinner className="size-6" /></div> : (
          <>
            <dl className="m-0 grid shrink-0 grid-cols-3 gap-x-4 gap-y-3.5 border-b border-border px-6 py-[18px] max-sm:grid-cols-2">{facts.map(([k, v]) => <div key={k} className="min-w-0"><dt className="text-[13px] text-muted-foreground">{k}</dt><dd className="m-0 truncate text-sm font-medium" title={v}>{v}</dd></div>)}</dl>
            <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-6 py-[18px]">
              {data.note && data.status !== 200 && <p className="rounded-lg border border-primary px-4 py-3 text-sm [overflow-wrap:anywhere]">{cut(data.note, 500)}</p>}
              {data.request ? <>{code('Request', data.request)}{data.response && code('Response', data.response)}</> : (
                <div className="flex min-h-[260px] flex-col items-center justify-center gap-3 px-8 text-center">
                  <p className="text-lg font-semibold">{data.keeps_content ? 'Nội dung lượt này không còn' : 'Lượt này không lưu nội dung'}</p>
                  <p className="text-sm leading-[22px] text-muted-foreground">{data.keeps_content ? 'Nội dung chỉ giữ 7 ngày, và chỉ có từ lúc bật lưu nội dung cho key.' : data.key_id === 'env' ? 'Key đặt trong cấu hình máy chủ không lưu nội dung. Muốn xem request và response thì tạo một key riêng rồi bật lưu nội dung.' : data.key_id === '?' ? 'Trát từ chối vì sai key nên không giữ gì ngoài giờ gọi và địa chỉ.' : 'Trát chỉ ghi lúc gọi, model, thời gian và kết quả. Muốn xem request và response thì bật lưu nội dung cho key, từ lượt gọi sau sẽ có.'}</p>
                  {!data.keeps_content && data.key_id !== 'env' && data.key_id !== '?' && <Button onClick={() => navigate(`/keys/${data.key_id}?tab=rights`)}>Mở Quyền và giới hạn</Button>}
                </div>
              )}
            </div>
            {canTry && <footer className="flex shrink-0 gap-2 border-t border-border px-6 py-3.5"><Button variant="primary" onClick={openTry}>Mở trong Chạy thử</Button></footer>}
          </>
        )}
      </div>
    </>
  )
}
