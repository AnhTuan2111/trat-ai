// trat-chat (Figma: Flow 12): trò chuyện nhiều lượt, có công cụ. Trang này không nối tới hệ thống nào, nên khi Trát gọi công cụ thì người thử đóng vai hệ thống: xem Trát
// gọi với tham số gì, sửa dữ liệu trả về rồi gửi. Mỗi lượt trả lời là một lần chạy; cả cuộc lưu thành một mục ở cột trái.
import { ArrowUp, CircleStop, Plus, Trash2, Wrench } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, type ChatMessage, type ChatSetup, type Tool, type ToolCall, type Trial } from '../../api'
import { ask } from '../../components/Overlay'
import { Box, CheckBox, Group, OptionCard, Select, TextArea, Title, Toggle } from '../../components/kit'
import { Button, cx, IconButton, Spinner } from '../../components/ui'
import { cut, dump, msText, today, vnDate } from '../../lib'
import { useLoad } from '../../useLoad'
import type { Bar } from './data'
import { useShared } from './forms'
import { Ground, RequestResponse } from './parts'
import { useTrial, waitTrial } from './state'

const MODEL = 'trat-chat'
type Talk = { messages: ChatMessage[] }

// Gemma viết chữ đậm, gạch đầu dòng kiểu Markdown; vẽ hai thứ đó, còn lại để chữ thường
function Rich({ text }: { text: string }) {
  const inline = (line: string): ReactNode[] => line.split(/(\*\*[^*]+\*\*)/g).map((part, i) => (part.startsWith('**') && part.endsWith('**') ? <strong key={i} className="font-semibold">{part.slice(2, -2)}</strong> : part))
  return (
    <div className="space-y-2">
      {text.split('\n').filter((line) => line.trim()).map((line, i) => {
        const bullet = line.match(/^(\s*)(?:[*-]|\d+\.)\s+(.*)$/)
        if (!bullet) return <p key={i}>{inline(line.replace(/^#+\s*/, ''))}</p>
        const number = line.match(/^\s*(\d+\.)/)?.[1]
        return <p key={i} className="flex gap-2.5" style={{ paddingLeft: Math.min(3, Math.floor(bullet[1].length / 2)) * 14 }}><span className="shrink-0">{number ?? '•'}</span><span>{inline(bullet[2])}</span></p>
      })}
    </div>
  )
}

const argsOf = (call: ToolCall) => { try { return JSON.parse(call.function.arguments || '{}') as Record<string, unknown> } catch { return { arguments: call.function.arguments } } }
const argsText = (call: ToolCall) => Object.entries(argsOf(call)).map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`)

function ToolAsk({ call, tool, ms, onAnswer }: { call: ToolCall; tool?: Tool; ms?: number; onAnswer: (content: string) => void }) {
  const [text, setText] = useState(() => dump(tool?.answer ?? {}))
  let broken: string | null = null
  try { JSON.parse(text) } catch (error) { broken = (error as Error).message }
  const args = argsText(call)
  return (
    <Box>
      <header className="flex flex-wrap items-center gap-2.5 border-b border-border px-5 py-3.5"><Wrench className="size-4" aria-hidden /><span className="measured text-[15px] font-semibold">{call.function.name}</span><span className="flex-1 text-[13px] text-muted-foreground">Trát muốn gọi công cụ này</span><span className="measured text-[13px] text-muted-foreground">{msText(ms ?? null)}</span></header>
      <div className="space-y-4 px-5 pt-4 pb-5">
        <div><p className="text-[13px] font-semibold">Gọi với</p>{args.length ? args.map((line) => <p key={line} className="measured mt-1 text-sm leading-[22px] [overflow-wrap:anywhere]">{line}</p>) : <p className="mt-1 text-sm text-muted-foreground">không có tham số</p>}</div>
        <div>
          <p className="mb-2 text-[13px] font-semibold">Dữ liệu trả về cho Trát</p>
          <textarea aria-label="Dữ liệu trả về cho Trát" spellCheck={false} className="input measured h-[250px] resize-none py-3 text-[13px] leading-[21px]" value={text} onChange={(event) => setText(event.target.value)} />
          {broken && <p role="alert" className="mt-1.5 text-[13px] font-medium text-primary">JSON hỏng: {broken}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" disabled={!!broken} onClick={() => onAnswer(JSON.stringify(JSON.parse(text)))}>Gửi cho Trát</Button>
          <Button onClick={() => onAnswer(JSON.stringify({ error: 'Hệ thống đang bận, chưa trả lời được' }))}>Báo công cụ lỗi</Button>
          <Button onClick={() => onAnswer(JSON.stringify({ total: 0, documents: [] }))}>Không tìm thấy gì</Button>
        </div>
      </div>
    </Box>
  )
}

function ToolDone({ call, answer, ms }: { call: ToolCall; answer: string; ms?: number }) {
  const [open, setOpen] = useState(false)
  let value: unknown = answer
  try { value = JSON.parse(answer) } catch { /* giữ nguyên chữ */ }
  return (
    <Box>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="block w-full px-5 py-3.5 text-left hover:bg-card focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary">
        <span className="flex items-center gap-2.5"><Wrench className="size-4" aria-hidden /><span className="measured text-sm font-semibold">{call.function.name}</span><span className="measured min-w-0 flex-1 truncate text-[13px] text-muted-foreground">{argsText(call).join(', ')}</span><span className="measured text-[13px] text-muted-foreground">{msText(ms ?? null)}</span></span>
        {!open && <span className="mt-1 block truncate pl-[26px] text-[13px] text-muted-foreground">{answer}</span>}
      </button>
      {open && <pre className="measured m-0 max-h-80 overflow-auto border-t border-border bg-card px-5 py-4 text-[13px] leading-[21px] whitespace-pre-wrap [overflow-wrap:anywhere]">{dump(value)}</pre>}
    </Box>
  )
}

function Composer({ busy, blocked, onSend, onStop, stopping }: { busy: boolean; blocked: boolean; onSend: (text: string) => void; onStop: () => void; stopping: boolean }) {
  const [text, setText] = useState('')
  const send = (event?: FormEvent) => { event?.preventDefault(); if (text.trim() && !busy && !blocked) { onSend(text.trim()); setText('') } }
  return (
    <form onSubmit={send} className="flex w-full max-w-[720px] items-end gap-3 rounded-2xl bg-background py-3 pr-3 pl-5 shadow-e2 focus-within:outline-2 focus-within:outline-primary">
      <textarea aria-label="Câu hỏi" rows={1} disabled={blocked} placeholder={blocked ? 'Trả lời công cụ ở trên trước đã' : 'Gõ câu hỏi'} value={text} onChange={(event) => setText(event.target.value)}
        ref={(el) => { if (el) { el.style.height = 'auto'; el.style.height = `${Math.min(el.scrollHeight, 160)}px` } }}
        onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) send(event) }}
        className="min-h-9 min-w-0 flex-1 resize-none bg-transparent py-1.5 text-base leading-6 outline-none placeholder:text-muted-foreground" />
      {busy
        ? <button type="button" aria-label="Dừng" title={stopping ? 'Đang dừng' : 'Dừng'} disabled={stopping} onClick={onStop} className="press grid size-9 shrink-0 place-items-center rounded-lg border border-input hover:bg-muted disabled:opacity-45"><CircleStop className="size-4" aria-hidden /></button>
        : <button type="submit" aria-label="Gửi" title="Gửi" disabled={!text.trim() || blocked} className="press grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground disabled:opacity-45 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"><ArrowUp className="size-4" aria-hidden /></button>}
    </form>
  )
}

export function ChatWork({ id, name, bar, view, viewSwitch, onSaved }: { id: string | null; name?: string; bar: Bar; view: string; viewSwitch: ReactNode; onSaved: (id: string) => void }) {
  const setup = useShared('chat')
  const saved = useLoad(id ? `input:${id}` : 'input:', () => (id ? api.input<Talk>(id) : Promise.resolve(null)))
  const [own, setOwn] = useState<ChatMessage[] | null>(id ? null : [])
  const messages = own ?? saved.data?.data.messages ?? []
  const [live, setLive] = useState<Trial | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const [tool, setTool] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const alive = useRef(true)
  const lastRun = messages.findLast((m) => m.trial)?.trial ?? null
  const { trial } = useTrial(view === 'json' ? lastRun : null, () => undefined)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [messages.length, !!live, failed])

  const last = messages.at(-1)
  const answered = new Set(messages.filter((m) => m.role === 'tool').map((m) => m.tool_call_id))
  const pending = last && last.role !== 'user' ? messages.findLast((m) => m.role === 'assistant')?.tool_calls?.filter((c) => !answered.has(c.id)) ?? [] : []

  const store = async (next: ChatMessage[], inputId: string | null) => {
    if (inputId) { await api.changeInput(inputId, { data: { messages: next } }); return inputId }
    return (await api.addInput(MODEL, cut(next[0].content ?? 'Cuộc mới', 60), { messages: next })).id
  }

  // gửi cả cuộc trò chuyện tới Trát rồi nối câu trả lời vào
  async function talk(next: ChatMessage[]) {
    const chat = setup.value
    if (!chat) return
    setOwn(next)
    setFailed(null)
    let inputId = id
    try {
      inputId = await store(next, id)
      const system: ChatMessage = { role: 'system', content: `${chat.system.trim()} Hôm nay là ngày ${vnDate(today())}.` }
      const clean = next.map(({ role, content, tool_calls, tool_call_id }) => ({ role, content: content ?? '', ...(tool_calls?.length ? { tool_calls } : {}), ...(tool_call_id ? { tool_call_id } : {}) }))
      const tools = chat.tools.filter((t) => t.on).map((t) => ({ type: 'function', function: { name: t.name, description: t.description, parameters: t.parameters } }))
      const first = await api.startTrial({ model: MODEL, input_id: inputId, options: { data: { messages: [system, ...clean], ...(tools.length ? { tools } : {}) } } })
      setLive(first)
      const done = await waitTrial(first, (t) => { if (alive.current) setLive(t) })
      setLive(null)
      if (done.status === 'ok' && done.result?.message) {
        const { content, tool_calls } = done.result.message
        const full = [...next, { role: 'assistant' as const, content: content ?? '', ...(tool_calls?.length ? { tool_calls } : {}), ms: done.ms ?? undefined, trial: done.id }]
        setOwn(full)
        await store(full, inputId)
      } else setFailed(done.status === 'stopped' ? 'Đã dừng, chưa có câu trả lời.' : done.error ?? 'Trát không trả lời được.')
    } catch (error) {
      setLive(null)
      setFailed((error as Error).message)
    }
    if (inputId && alive.current) onSaved(inputId)
  }

  const send = (text: string) => talk([...messages, { role: 'user', content: text }])
  function answer(call: ToolCall, content: string) {
    const next: ChatMessage[] = [...messages, { role: 'tool', tool_call_id: call.id, content }]
    // Trát gọi nhiều công cụ một lúc thì đợi trả lời đủ rồi mới gửi
    if (pending.length > 1) { setOwn(next); if (id) store(next, id) } else talk(next)
  }
  const retry = () => { const at = messages.findLastIndex((m) => m.role !== 'assistant'); talk(messages.slice(0, at + 1)) }
  function judge(index: number, verdict: 'ok' | 'wrong') {
    const next = messages.map((m, i) => (i === index ? { ...m, verdict: m.verdict === verdict ? undefined : verdict } : m))
    setOwn(next)
    if (id) store(next, id).catch((error: Error) => toast.error(error.message))
  }

  const turns = messages.filter((m) => m.role === 'user').length
  if (tool !== null && setup.value) return <>{bar('Công cụ', '')}<ToolEditor chat={setup.value} name={tool} onSave={setup.save} onDone={() => setTool(null)} /></>
  const header = bar(name ?? 'Cuộc mới', turns ? `${turns} câu` : '', lastRun && viewSwitch)
  if (view === 'json' && lastRun) return <>{header}{trial?.result ? <RequestResponse trial={trial} /> : <div className="grid flex-1 place-items-center bg-muted"><Spinner className="size-6" /></div>}</>

  return (
    <>
      {header}
      <div className="flex min-h-0 flex-1 max-lg:flex-col">
        <section aria-label="Cuộc trò chuyện" className="flex min-h-0 min-w-0 flex-1 flex-col bg-muted max-lg:min-h-[70vh]">
          <div className="min-h-0 flex-1 overflow-y-auto px-8 pt-8 max-lg:px-4">
            <div className={cx('mx-auto flex max-w-[720px] flex-col gap-[22px] pb-4', !messages.length && !live && 'min-h-full justify-center')}>
              {!messages.length && !live && (
                <>
                  <Title>Hỏi thử một câu</Title>
                  <div className="space-y-3">{setup.value?.questions.map(([q, note]) => <OptionCard key={q} title={q} sub={note} onClick={() => send(q)} />)}</div>
                </>
              )}
              {messages.map((m, i) => {
                if (m.role === 'user') return <p key={i} className="ml-auto max-w-[78%] rounded-2xl bg-background px-4 py-3 text-[15px] leading-6 whitespace-pre-wrap shadow-e1">{m.content}</p>
                if (m.role === 'tool') return null
                return (
                  <div key={i} className="space-y-3.5">
                    {m.content?.trim() && <div className="text-[15px] leading-6"><Rich text={m.content} /></div>}
                    {m.tool_calls?.map((call) => {
                      const reply = messages.find((x) => x.role === 'tool' && x.tool_call_id === call.id)
                      return reply ? <ToolDone key={call.id} call={call} answer={reply.content ?? ''} ms={m.ms} /> : <ToolAsk key={call.id} call={call} tool={setup.value?.tools.find((t) => t.name === call.function.name)} ms={m.ms} onAnswer={(content) => answer(call, content)} />
                    })}
                    {!m.tool_calls?.length && !m.content?.trim() && <p className="text-muted-foreground">Trát trả về câu trống.</p>}
                    {!m.tool_calls?.length && (
                      <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
                        <span className="mr-1">Trả lời trong {msText(m.ms ?? null)}</span>
                        <Button size="sm" aria-pressed={m.verdict === 'ok'} variant={m.verdict === 'ok' ? 'primary' : 'outline'} onClick={() => judge(i, 'ok')}>Đúng</Button>
                        <Button size="sm" aria-pressed={m.verdict === 'wrong'} variant={m.verdict === 'wrong' ? 'primary' : 'outline'} onClick={() => judge(i, 'wrong')}>Sai</Button>
                        {i === messages.length - 1 && !live && <Button size="sm" onClick={retry}>Thử lại</Button>}
                      </div>
                    )}
                  </div>
                )
              })}
              {live && <p role="status" className="flex items-center gap-2.5 text-sm text-muted-foreground"><Spinner className="text-primary" />Trát đang trả lời, {Math.round(live.progress?.seconds ?? 0)} giây</p>}
              {failed && <div role="alert" className="flex flex-wrap items-center gap-3"><p className="font-medium text-primary">{failed}</p><Button size="sm" onClick={retry}>Thử lại</Button></div>}
              <div ref={end} />
            </div>
          </div>
          <div className="flex shrink-0 justify-center px-8 pt-3 pb-7 max-lg:px-4"><Composer busy={!!live} blocked={pending.length > 0} stopping={!!live?.progress?.stopping} onSend={send} onStop={() => live && api.stopTrial(live.id)} /></div>
        </section>
        <aside aria-label="Công cụ và lời nhắc" className="w-[300px] shrink-0 space-y-[18px] overflow-y-auto border-l border-border bg-background px-4 py-[18px] max-lg:w-full max-lg:border-t max-lg:border-l-0">
          <Group label="Công cụ" action={<Button size="sm" onClick={() => setTool('')}>Thêm</Button>}>
            {setup.value?.tools.map((t) => (
              <div key={t.name} className="flex items-center gap-2.5 rounded-lg hover:bg-card">
                <button type="button" onClick={() => setTool(t.name)} title="Sửa công cụ" className="flex min-w-0 flex-1 items-center gap-2.5 rounded-lg px-2 py-2 text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary">
                  <Wrench className="size-4 shrink-0" aria-hidden /><span className="min-w-0"><span className="measured block truncate text-[13px] font-medium">{t.name}</span><span className="block truncate text-xs text-muted-foreground">{t.description}</span></span>
                </button>
                <Toggle label={`Cho dùng ${t.name}`} on={t.on} onChange={(on) => setup.save({ ...setup.value!, tools: setup.value!.tools.map((x) => (x.name === t.name ? { ...x, on } : x)) })} />
              </div>
            ))}
          </Group>
          {setup.value && <SystemPrompt key={setup.value.system} chat={setup.value} onSave={setup.save} />}
          {setup.changed && <Button size="sm" onClick={async () => { if (await ask({ title: 'Về bộ công cụ mẫu?', body: 'Công cụ và lời nhắc bạn đã sửa sẽ mất.', ok: 'Về bộ mẫu', danger: true })) setup.save(null) }}>Về bộ mẫu</Button>}
        </aside>
      </div>
    </>
  )
}

function SystemPrompt({ chat, onSave }: { chat: ChatSetup; onSave: (chat: ChatSetup) => void }) {
  const [text, setText] = useState(chat.system)
  return (
    <Group label="Lời nhắc hệ thống">
      <TextArea aria-label="Lời nhắc hệ thống" min={4} className="text-[13px]" value={text} onChange={(event) => setText(event.target.value)} onBlur={() => { if (text !== chat.system) onSave({ ...chat, system: text }) }} />
      <p className="mt-1.5 text-xs text-muted-foreground">Trang này tự nối thêm ngày hôm nay. Sửa xong thì áp cho câu hỏi sau.</p>
    </Group>
  )
}

// ---------- sửa công cụ ----------

type Param = { name: string; type: string; required: boolean; description: string }
const TYPES = [{ id: 'string', name: 'Chữ' }, { id: 'number', name: 'Số' }, { id: 'boolean', name: 'Có, không' }]

function ToolEditor({ chat, name, onSave, onDone }: { chat: ChatSetup; name: string; onSave: (chat: ChatSetup) => Promise<void>; onDone: () => void }) {
  const old = chat.tools.find((t) => t.name === name)
  const [title, setTitle] = useState(old?.name ?? '')
  const [when, setWhen] = useState(old?.description ?? '')
  const [params, setParams] = useState<Param[]>(() => Object.entries(old?.parameters.properties ?? {}).map(([key, p]) => ({ name: key, type: p.type, description: p.description ?? '', required: !!old?.parameters.required?.includes(key) })))
  const [answer, setAnswer] = useState(() => dump(old?.answer ?? { total: 0 }))
  let broken: string | null = null
  try { JSON.parse(answer) } catch (error) { broken = (error as Error).message }
  const taken = title !== name && chat.tools.some((t) => t.name === title)
  const wrong = !/^[a-zA-Z_][\w-]*$/.test(title) ? 'Tên chỉ gồm chữ không dấu, số và gạch dưới' : taken ? 'Đã có công cụ tên này' : null
  const put = (i: number, change: Partial<Param>) => setParams(params.map((p, k) => (k === i ? { ...p, ...change } : p)))

  async function save() {
    const kept = params.filter((p) => p.name.trim())
    const next: Tool = { name: title, description: when.trim(), on: old?.on ?? true, answer: JSON.parse(answer), parameters: { type: 'object', properties: Object.fromEntries(kept.map((p) => [p.name, { type: p.type, ...(p.description ? { description: p.description } : {}) }])), required: kept.filter((p) => p.required).map((p) => p.name) } }
    await onSave({ ...chat, tools: old ? chat.tools.map((t) => (t.name === name ? next : t)) : [...chat.tools, next] })
    onDone()
  }
  return (
    <Ground>
      <div className="flex flex-wrap items-center gap-2.5">
        <Title className="flex-1">{old ? 'Sửa công cụ' : 'Thêm công cụ'}</Title>
        {old && <Button variant="danger" onClick={async () => { if (await ask({ title: `Xoá công cụ ${name}?`, ok: 'Xoá', danger: true })) { await onSave({ ...chat, tools: chat.tools.filter((t) => t.name !== name) }); onDone() } }}>Xoá</Button>}
        <Button onClick={onDone}>Thôi</Button>
        <Button variant="primary" disabled={!!wrong || !when.trim() || !!broken} onClick={save}>Lưu</Button>
      </div>
      <div className="grid items-start gap-7 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="space-y-5">
          <Group label="Tên công cụ" meta={title && wrong ? <span className="font-medium text-primary">{wrong}</span> : undefined}><input aria-label="Tên công cụ" className="input measured" placeholder="search_documents" value={title} onChange={(event) => setTitle(event.target.value.trim())} /></Group>
          <Group label="Dùng khi nào" meta="Trát đọc câu này để chọn công cụ"><TextArea aria-label="Dùng khi nào" min={3} value={when} onChange={(event) => setWhen(event.target.value)} /></Group>
          <Group label="Tham số">
            <Box className="overflow-x-auto">
              <div className="min-w-[540px]">
                <div className="grid grid-cols-[130px_110px_70px_1fr_32px] gap-2.5 px-4 pt-3 pb-1 text-xs font-medium text-muted-foreground"><span>Tên</span><span>Kiểu</span><span>Bắt buộc</span><span>Mô tả cho Trát</span><span /></div>
                {params.map((p, i) => (
                  <div key={i} className="grid grid-cols-[130px_110px_70px_1fr_32px] items-center gap-2.5 px-4 py-1.5">
                    <input aria-label="Tên tham số" className="input measured px-2.5 text-[13px]" value={p.name} onChange={(event) => put(i, { name: event.target.value.replace(/\W/g, '') })} />
                    <Select label="Kiểu" value={p.type} options={TYPES} onChange={(type) => put(i, { type })} />
                    <button type="button" role="checkbox" aria-checked={p.required} aria-label="Bắt buộc" onClick={() => put(i, { required: !p.required })} className="justify-self-center rounded focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"><CheckBox on={p.required} /></button>
                    <input aria-label="Mô tả" className="input px-2.5 text-[13px]" value={p.description} onChange={(event) => put(i, { description: event.target.value })} />
                    <IconButton label={`Bỏ ${p.name}`} onClick={() => setParams(params.filter((_, k) => k !== i))}><Trash2 className="size-4" aria-hidden /></IconButton>
                  </div>
                ))}
              </div>
              <button type="button" onClick={() => setParams([...params, { name: '', type: 'string', required: false, description: '' }])} className="press flex items-center gap-2 px-5 py-3 text-sm font-medium hover:text-primary"><Plus className="size-4" aria-hidden />Thêm tham số</button>
            </Box>
          </Group>
        </div>
        <Group label="Dữ liệu trả về khi chạy thử" meta="Trang này không nối tới hệ thống nào">
          <textarea aria-label="Dữ liệu trả về khi chạy thử" spellCheck={false} className="input measured h-[420px] resize-none py-3 text-[13px] leading-[21px]" value={answer} onChange={(event) => setAnswer(event.target.value)} />
          {broken && <p role="alert" className="mt-1.5 text-[13px] font-medium text-primary">JSON hỏng: {broken}</p>}
        </Group>
      </div>
    </Ground>
  )
}
