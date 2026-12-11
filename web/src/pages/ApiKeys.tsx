// Trang API key theo các màn "API key" trong Figma (issue #40): bảng key kèm cột tần suất sử dụng 30 ngày của từng key,
// các lần gọi gần nhất, khung Kết nối (base URL, tên model, lệnh gọi thử curl, Python, Spring AI). Tạo key mở hộp nhập
// tên, key hiện đúng một lần trong khung vàng (máy chủ chỉ lưu bản băm); thu hồi thì hỏi lại. Key của cấu hình máy chủ
// (biến TRAT_API_TOKEN) không thu hồi trên web được.
import { Copy } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, type ApiKey, type RecentCall } from '../api'
import { CodeBlock } from '../components/blocks'
import { ask } from '../components/Overlay'
import { Button, Card, cx, decimal, ErrorNote, IconButton, SkeletonRows, Tabs } from '../components/ui'
import { MODELS } from '../models'
import { loaders } from '../cache'
import { useLoad } from '../useLoad'

const two = (n: number) => String(n).padStart(2, '0')
const day = (ts: number) => { const d = new Date(ts * 1000); return `${two(d.getDate())}/${two(d.getMonth() + 1)}/${d.getFullYear()}` }
const moment = (ts: number | null) => {
  if (!ts) return 'chưa gọi'
  const d = new Date(ts * 1000)
  return `${two(d.getHours())}:${two(d.getMinutes())} ${two(d.getDate())}/${two(d.getMonth() + 1)}`
}

function Usage({ days, errors }: { days: number[]; errors: number[] }) {
  const top = Math.max(1, ...days)
  const total = days.reduce((a, b) => a + b, 0)
  return (
    <span className="flex items-center gap-3">
      <span className="flex h-6 items-end gap-px" aria-hidden>
        {days.map((n, i) => (
          <span key={i} className={cx('w-[3px] rounded-[1px]', !n ? 'bg-border' : errors[i] ? 'bg-primary' : 'bg-foreground')}
            style={{ height: n ? 4 + Math.round((20 * n) / top) : 2 }} />
        ))}
      </span>
      <span className="measured text-[13px] font-bold">{total}</span>
      <span className="visually-hidden">lần gọi trong 30 ngày</span>
    </span>
  )
}

function Dialog({ open, onClose, children }: { open: boolean; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (open) ref.current?.showModal()
    else ref.current?.close()
  }, [open])
  return (
    <dialog ref={ref} onClose={onClose} className="ask m-auto w-[min(30rem,calc(100vw-2rem))] rounded-xl border-0 bg-background p-0 text-foreground shadow-e3">
      {open && <div className="space-y-3.5 p-6">{children}</div>}
    </dialog>
  )
}

function snippets(base: string): Record<string, string> {
  return {
    curl: `curl ${base}/chat/completions \\
  -H "Authorization: Bearer $KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"model": "trat-extract", "messages": [{"role": "user",
    "content": "<du_lieu>{\\"text\\": \\"...\\"}</du_lieu>"}]}'`,
    python: `from openai import OpenAI

client = OpenAI(
    base_url="${base}",
    api_key="<key>",
)
text = '<du_lieu>{"text": "..."}</du_lieu>'
reply = client.chat.completions.create(
    model="trat-extract",
    messages=[{"role": "user", "content": text}],
)
print(reply.choices[0].message.content)`,
    spring: `# application.properties
spring.ai.openai.base-url=${base}
spring.ai.openai.api-key=\${TRAT_API_KEY}
spring.ai.openai.chat.model=trat-extract`,
  }
}

function Connect() {
  const base = `${window.location.origin}/v1`
  const [tab, setTab] = useState<'curl' | 'python' | 'spring'>('curl')
  const code = snippets(base)
  return (
    <Card className="space-y-4 p-6">
      <h2>Kết nối</h2>
      <div className="space-y-1.5">
        <p className="text-xs font-medium text-muted-foreground">Base URL</p>
        <div className="flex h-10 items-center gap-2 rounded-lg border border-input pr-1 pl-3">
          <span className="measured min-w-0 flex-1 truncate text-[13px]">{base}</span>
          <IconButton label="Chép base URL" onClick={() => navigator.clipboard.writeText(base).then(() => toast.success('Đã chép'))}>
            <Copy className="size-4" aria-hidden />
          </IconButton>
        </div>
      </div>
      <div className="space-y-1.5">
        <p className="text-xs font-medium text-muted-foreground">Model</p>
        <p className="flex flex-wrap gap-1.5">
          {MODELS.map((m) => <span key={m.id} className="measured rounded-md bg-card px-2 py-[3px] text-xs font-medium" title={m.title}>{m.id}</span>)}
        </p>
      </div>
      <Tabs label="Lệnh gọi thử" value={tab} onChange={setTab} className="border-b border-border"
        items={[{ id: 'curl', name: 'curl' }, { id: 'python', name: 'Python' }, { id: 'spring', name: 'Spring AI' }]} />
      <CodeBlock small copy={code[tab]}>{code[tab]}</CodeBlock>
    </Card>
  )
}

function Recent() {
  const { data, error, reload } = useLoad('recentCalls', loaders.recentCalls)
  return (
    <section className="space-y-3">
      <h2>Lần gọi gần nhất</h2>
      <Card className="overflow-hidden">
        {error && <ErrorNote message={error} onRetry={reload} />}
        {!error && !data && <SkeletonRows rows={3} />}
        {data && !data.length && <p className="px-4 py-4 text-muted-foreground">Chưa có lần gọi nào.</p>}
        {data && data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] border-collapse text-left">
              <thead>
                <tr className="border-b border-border bg-card text-xs text-muted-foreground">
                  <th className="py-2 pl-4 font-medium">Lúc</th>
                  <th className="font-medium">Key</th>
                  <th className="font-medium">Model</th>
                  <th className="text-right font-medium">Thời gian</th>
                  <th className="pr-4 text-right font-medium">Kết quả</th>
                </tr>
              </thead>
              <tbody>
                {data.map((call: RecentCall, i) => (
                  <tr key={i} className="border-b border-border last:border-0">
                    <td className="measured py-2.5 pl-4 text-[13px]">{moment(call.ts)}</td>
                    <td className="text-sm">{call.key}</td>
                    <td className="measured text-[13px]">{call.model}</td>
                    <td className="measured text-right text-[13px]">{decimal(call.ms / 1000)} giây</td>
                    <td className={cx('measured pr-4 text-right text-[13px]', call.status === 200 ? 'text-muted-foreground' : 'font-bold text-primary')}>{call.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </section>
  )
}

export function ApiKeysPage() {
  const { data, error, reload } = useLoad('keys', loaders.keys)
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [created, setCreated] = useState<{ name: string; key: string } | null>(null)

  async function create(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) {
      setProblem('Nhập tên bên sẽ gọi Trát, để sau này biết key nào của ai.')
      return
    }
    setBusy(true)
    setProblem('')
    try {
      const key = await api.createKey(name)
      setCreating(false)
      setName('')
      setCreated({ name: key.name, key: key.key })
      reload()
    } catch (reason) {
      setProblem(`Không tạo được key: ${(reason as Error).message}`)
    } finally {
      setBusy(false)
    }
  }

  async function revoke(key: ApiKey) {
    const yes = await ask({
      title: `Thu hồi key “${key.name}”?`,
      body: 'Hệ thống đang dùng key này sẽ bị từ chối ngay từ request sau. Thu hồi rồi không dùng lại được, phải tạo key mới.',
      ok: 'Thu hồi key',
      danger: true,
    })
    if (!yes) return
    try {
      await api.revokeKey(key.id)
      toast.success(`Đã thu hồi key ${key.name}`)
      reload()
    } catch (reason) {
      toast.error((reason as Error).message)
    }
  }

  const rows = data ? [
    ...(data.server.enabled ? [{ id: 'env', name: 'Cấu hình máy chủ', prefix: 'TRAT_API_TOKEN', created: null, last: data.server.last_used, days: data.server.days, errors: data.server.errors_days, key: null }] : []),
    ...data.keys.map((key) => ({ id: key.id, name: key.name, prefix: key.prefix, created: key.created, last: key.last_used, days: key.days, errors: key.errors_days, key })),
  ] : []

  return (
    <div className="flex-1 bg-muted px-12 pt-9 pb-12 max-md:px-4 short:pt-6">
      <div className="mb-7 flex items-center gap-3 short:mb-5">
        <h1>API key</h1>
        <span className="flex-1" />
        <Button variant="primary" onClick={() => { setCreating(true); setProblem('') }}>Tạo key</Button>
      </div>
      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_440px] xl:grid-cols-[minmax(0,1fr)_520px]">
        <div className="grid min-w-0 gap-8">
          <Card className="overflow-hidden">
            {error && <ErrorNote message={error} onRetry={reload} />}
            {!error && !data && <SkeletonRows />}
            {data && !rows.length && <p className="px-4 py-5 text-muted-foreground">Chưa có key nào. Tạo một key cho hệ thống sẽ gọi Trát.</p>}
            {rows.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[580px] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-border bg-card text-xs text-muted-foreground">
                      <th className="py-2.5 pl-4 font-medium">Tên</th>
                      <th className="font-medium">Tạo ngày</th>
                      <th className="font-medium">Gọi gần nhất</th>
                      <th className="font-medium">Tần suất sử dụng</th>
                      <th className="pr-4"><span className="visually-hidden">Thao tác</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={row.id} className="border-b border-border last:border-0">
                        <td className="py-3 pl-4">
                          <span className="block text-sm font-medium">{row.name}</span>
                          <span className="measured block text-xs text-muted-foreground">{row.prefix}</span>
                        </td>
                        <td className="measured text-[13px]">{row.created ? day(row.created) : 'cấu hình'}</td>
                        <td className="measured text-[13px]">{moment(row.last)}</td>
                        <td><Usage days={row.days} errors={row.errors} /></td>
                        <td className="pr-4 text-right">{row.key && <Button variant="danger" size="sm" onClick={() => revoke(row.key)}>Thu hồi</Button>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
          <Recent />
        </div>
        <Connect />
      </div>

      <Dialog open={creating} onClose={() => setCreating(false)}>
        <form onSubmit={create} className="space-y-3.5">
          <h2>Tạo key</h2>
          <p className="leading-[22px]">Đặt tên theo hệ thống sẽ gọi Trát, để sau này biết key nào của ai.</p>
          <input className="input" autoFocus aria-label="Tên key" value={name} aria-invalid={problem ? true : undefined}
            onChange={(event) => { setName(event.target.value); setProblem('') }} />
          {problem && <p role="alert" className="text-[13px] font-medium text-primary">{problem}</p>}
          <div className="flex justify-end gap-2">
            <Button onClick={() => setCreating(false)}>Huỷ</Button>
            <Button variant="primary" type="submit" busy={busy}>Tạo key</Button>
          </div>
        </form>
      </Dialog>
      <Dialog open={!!created} onClose={() => setCreated(null)}>
        <h2>Key mới: {created?.name}</h2>
        <p className="leading-[22px]">Chép key này ngay. Trát chỉ lưu bản băm, đóng hộp này là không xem lại được nữa.</p>
        <div className="flex items-center gap-2 rounded-lg bg-primary/6 py-2 pr-2 pl-3.5 ring-1 ring-primary/20">
          <span className="measured min-w-0 flex-1 text-sm font-medium break-all">{created?.key}</span>
          <IconButton label="Chép key" className="hover:bg-background/60" onClick={() => created && navigator.clipboard.writeText(created.key).then(() => toast.success('Đã chép key'))}>
            <Copy className="size-4" aria-hidden />
          </IconButton>
        </div>
        <div className="flex justify-end">
          <Button variant="primary" onClick={() => setCreated(null)}>Đã chép, đóng</Button>
        </div>
      </Dialog>
    </div>
  )
}
