// Trang API key, theo các màn API keys trong Figma (Flow 4): tạo key có tên cho từng bên gọi /v1, key hiện đúng một
// lần trong hộp Key created dialog (máy chủ chỉ lưu bản băm), thu hồi key sau khi hỏi lại, và cách cấu hình bên gọi.
// Key của cấu hình máy chủ (biến TRAT_API_TOKEN) hiện ở dòng đầu, không thu hồi trên web được.
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type ApiKey } from '../api'
import { CodeBlock, KeyCreatedDialog, KeyRow } from '../components/blocks'
import { ask } from '../components/Overlay'
import { Button, ErrorNote, PageHeader, Panel, SkeletonRows } from '../components/ui'
import { useLoad } from '../useLoad'

const day = (ts: number) => new Date(ts * 1000).toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' })
const last = (ts: number | null) => (ts ? new Date(ts * 1000).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' }) : 'chưa gọi')

export function ApiKeysPage() {
  const { data, error, reload } = useLoad(api.keys)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [created, setCreated] = useState<{ name: string; key: string } | null>(null)

  async function create(event: React.FormEvent) {
    event.preventDefault()
    if (!name.trim()) {
      setProblem('Nhập tên bên sẽ gọi Trát trước, ví dụ QLVB bản dev, để sau này biết key nào của ai.')
      return
    }
    setBusy(true)
    setProblem('')
    try {
      const key = await api.createKey(name)
      setCreated({ name: key.name, key: key.key })
      setName('')
      reload()
    } catch (error) {
      setProblem(`Không tạo được key: ${(error as Error).message}`)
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
    } catch (problem) {
      toast.error((problem as Error).message)
    }
  }

  const base = `${window.location.origin}/v1`
  return (
    <>
      <PageHeader title="API key" />
      <div className="space-y-4">
        <Panel
          title="Key đang dùng"
          action={
            <form onSubmit={create} className="flex flex-col items-end gap-1.5">
              <span className="flex items-center gap-2">
                <input className="input w-72" placeholder="Tên bên gọi, ví dụ QLVB bản dev" value={name} aria-label="Tên key"
                  aria-invalid={problem ? true : undefined} aria-describedby={problem ? 'key-problem' : undefined}
                  onChange={(event) => { setName(event.target.value); setProblem('') }} />
                <Button variant="primary" type="submit" busy={busy}>Tạo key</Button>
              </span>
              {problem && <span id="key-problem" role="alert" className="max-w-[26rem] text-right text-[13px] font-medium text-son">{problem}</span>}
            </form>
          }
          bodyClass="px-4 pt-2 pb-4"
        >
          {error && <ErrorNote message={error} onRetry={reload} />}
          {!error && !data && <SkeletonRows />}
          {data && (
            <div className="overflow-x-auto">
              <div className="min-w-[760px]">
                <KeyRow head name="Tên" keyText="Key" created="Tạo ngày" lastUsed="Gọi gần nhất" calls="Lần gọi" />
                {data.server.enabled && (
                  <KeyRow name="Cấu hình máy chủ" keyText="TRAT_API_TOKEN" created="cấu hình" lastUsed={last(data.server.last_used)} calls={data.server.calls} />
                )}
                {data.keys.map((key) => (
                  <KeyRow key={key.id} name={key.name} keyText={key.prefix} created={day(key.created)} lastUsed={last(key.last_used)}
                    calls={key.calls} onRevoke={() => revoke(key)} />
                ))}
                {!data.keys.length && !data.server.enabled && <p className="px-3 py-4 text-muted">Chưa có key nào. Tạo một key cho hệ thống sẽ gọi Trát.</p>}
              </div>
            </div>
          )}
        </Panel>

        <Panel title="Cách gọi" bodyClass="space-y-3 px-4 pt-1 pb-4">
          <p className="text-ink-2">Trên trang quản trị của hệ thống quản lý văn bản, thêm nhà cung cấp Tùy chỉnh với base URL và key dưới đây, rồi chọn model trat-* cho từng tác vụ.</p>
          <CodeBlock copy={base}>{`Nhà cung cấp   Tùy chỉnh (chuẩn API của OpenAI)\nBase URL       ${base}\nAPI key        key tạo ở trên\nModel          trat-ocr, trat-extract, trat-classify, trat-sign-layout`}</CodeBlock>
        </Panel>
      </div>
      {created && <KeyCreatedDialog name={created.name} value={created.key} onClose={() => setCreated(null)} />}
    </>
  )
}
