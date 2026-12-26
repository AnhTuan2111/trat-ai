// trat-search (Figma: Flow 10): gõ câu hỏi, xem từng cụm từ thành bộ lọc nào, thử nhiều câu một lúc, sửa tiêu chí. Ô hỏi có sẵn nút gửi nên trang không có nút Chạy.
import { ArrowUp, Search } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api, type Criterion, type SearchItem } from '../../api'
import { Box, Chip, FieldRow, ListRow, Modal, Panel, Table, Td, Title, Toggle, Tr } from '../../components/kit'
import { Button, cx, Spinner } from '../../components/ui'
import { isoDate, msText, today, vnDate } from '../../lib'
import { useLoad } from '../../useLoad'
import type { DataView } from './data'
import { useShared, type FormProps } from './forms'
import { Ground } from './parts'
import { KINDS, useWorkspace } from './state'

type Query = { q?: string; questions?: string[]; today: string }

export function AskBox({ start = '', busy, onAsk, placeholder = 'Gõ như đang hỏi đồng nghiệp', autoFocus, onStop }: { start?: string; busy?: boolean; onAsk: (text: string) => void; placeholder?: string; autoFocus?: boolean; onStop?: () => void }) {
  const [text, setText] = useState(start)
  const send = (event: FormEvent) => { event.preventDefault(); if (text.trim() && !busy) onAsk(text.trim()) }
  return (
    <form onSubmit={send} className="flex items-center gap-3.5 rounded-2xl bg-background py-3.5 pr-3.5 pl-5 shadow-e2 focus-within:outline-2 focus-within:outline-primary">
      <Search className="size-5 shrink-0" aria-hidden />
      <input autoFocus={autoFocus} aria-label="Câu hỏi" placeholder={placeholder} value={text} onChange={(event) => setText(event.target.value)} className="min-w-0 flex-1 bg-transparent text-xl font-medium outline-none placeholder:text-muted-foreground" />
      <button type={busy && onStop ? 'button' : 'submit'} aria-label="Gửi" title="Gửi" onClick={busy ? onStop : undefined} disabled={!text.trim() || (busy && !onStop)} className="press grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground disabled:opacity-45 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
        {busy ? <Spinner /> : <ArrowUp className="size-4" aria-hidden />}
      </button>
    </form>
  )
}

function ManyModal({ start, onRun, onClose }: { start: string[]; onRun: (questions: string[]) => void; onClose: () => void }) {
  const [text, setText] = useState(start.join('\n'))
  const list = text.split('\n').map((x) => x.trim()).filter(Boolean)
  return (
    <Modal title="Thử nhiều câu một lúc" width={620} onClose={onClose} footer={<><Button onClick={onClose}>Thôi</Button><Button variant="primary" disabled={!list.length} onClick={() => { onRun(list); onClose() }}>Chạy {list.length} câu</Button></>}>
      <p className="text-sm text-muted-foreground">Mỗi dòng một câu hỏi.</p>
      <textarea autoFocus aria-label="Các câu hỏi" className="input h-[44vh] resize-none py-2.5 leading-6" value={text} onChange={(event) => setText(event.target.value)} />
    </Modal>
  )
}

export function SearchForm({ model, bar, title, start, onCancel, fresh }: FormProps) {
  const examples = useLoad(`examples:${model}`, () => api.examples<{ q: string }>(model))
  const { value: criteria } = useShared('criteria')
  const { run, busy } = useWorkspace()
  const data = start as Partial<Query>
  const [day, setDay] = useState(vnDate(data.today ?? today()))
  const [many, setMany] = useState(false)
  const [editing, setEditing] = useState(false)
  const iso = isoDate(day)
  const valid = /^\d{4}-\d{2}-\d{2}$/.test(iso) && !Number.isNaN(Date.parse(iso))
  const at = valid ? iso : today()
  const list = examples.data?.map((x) => x.q) ?? []
  const batch = (questions: string[]) => run(questions.length === 1 ? questions[0] : `${questions.length} câu hỏi`, questions.length === 1 ? { q: questions[0], today: at } : { questions, today: at })
  if (editing) return <>{bar('Tiêu chí tìm kiếm', '')}<Criteria onDone={() => setEditing(false)} /></>
  return (
    <>
      {bar(title, fresh ? 'chưa hỏi' : '', onCancel && <Button size="sm" onClick={onCancel}>Về kết quả</Button>)}
      <div className="min-h-0 flex-1 overflow-y-auto bg-muted px-6 py-10">
        <div className="mx-auto max-w-[760px] space-y-7">
          <Title>Bạn muốn tìm văn bản nào?</Title>
          <AskBox autoFocus start={data.q ?? ''} busy={busy} onAsk={(q) => run(q, { q, today: at })} />
          <div>
            <div className="flex items-center"><span className="flex-1 text-sm font-semibold">Câu thử</span><Button size="sm" onClick={() => setMany(true)}>Thử nhiều câu một lúc</Button></div>
            <Box className="mt-2.5">{list.slice(0, 6).map((q) => <ListRow key={q} name={q} onClick={() => run(q, { q, today: at })} />)}</Box>
          </div>
          <div className="flex flex-wrap items-center gap-2.5 text-sm text-muted-foreground">
            <label className="flex items-center gap-2">Hôm nay là <input aria-label="Ngày hôm nay" aria-invalid={!valid} className="input h-8 w-[112px] text-[13px]" value={day} onChange={(event) => setDay(event.target.value)} /></label>
            <span className="flex-1">tìm theo {criteria?.filter((c) => !c.off).length ?? 0} tiêu chí</span>
            <Button size="sm" onClick={() => setEditing(true)}>Sửa tiêu chí</Button>
          </div>
        </div>
      </div>
      {many && <ManyModal start={data.questions ?? list} onRun={batch} onClose={() => setMany(false)} />}
    </>
  )
}

const TYPE_NOTES: Record<string, string> = { ORG: 'tên cơ quan bất kỳ', TEXT: 'chữ tự do', PERSON: 'tên người', DATE: 'khoảng ngày' }

// Trát nhận ra bảy loại tiêu chí, nên ở đây chỉ bật tắt và sửa danh sách giá trị, không thêm loại mới được
function Criteria({ onDone }: { onDone: () => void }) {
  const { value, save, changed } = useShared('criteria')
  const [adding, setAdding] = useState('')
  if (!value) return <Ground><Spinner className="mx-auto size-6" /></Ground>
  const put = (key: string, change: Partial<Criterion>) => save(value.map((c) => (c.key === key ? { ...c, ...change } : c)))
  return (
    <Ground narrow>
      <div className="flex flex-wrap items-center gap-2.5"><Title className="flex-1">Tiêu chí tìm kiếm</Title>{changed && <Button onClick={() => save(null)}>Về bộ mẫu</Button>}<Button variant="primary" onClick={onDone}>Xong</Button></div>
      <p className="text-sm text-muted-foreground">Tắt tiêu chí nào thì Trát để phần ấy của câu hỏi vào từ khoá.</p>
      <Box>
        {value.map((c) => (
              <Panel key={c.key} title={<span className={cx(c.off && 'text-muted-foreground')}>{c.name}</span>} action={<Toggle label={`Dùng tiêu chí ${c.name}`} on={!c.off} onChange={(on) => put(c.key, { off: !on })} />} meta={c.values ? c.values.join(', ') : TYPE_NOTES[c.type]} count={c.values ? `${c.values.length} giá trị` : undefined} defaultOpen={false}>
                {c.values ? (
                  <form className="flex flex-wrap items-center gap-2 border-b border-border py-4 pr-5 pl-[46px]" onSubmit={(event) => { event.preventDefault(); const next = adding.trim(); if (next && !c.values!.includes(next)) put(c.key, { values: [...c.values!, next] }); setAdding('') }}>
                    {c.values.map((v) => <Chip key={v} onRemove={() => put(c.key, { values: c.values!.filter((x) => x !== v) })}>{v}</Chip>)}
                    <input aria-label={`Thêm giá trị cho ${c.name}`} placeholder="Thêm giá trị" className="input h-8 w-48 text-[13px]" value={adding} onChange={(event) => setAdding(event.target.value)} />
                    <Button type="submit" size="sm" disabled={!adding.trim()}>Thêm</Button>
                  </form>
                ) : <p className="border-b border-border py-3.5 pr-5 pl-[46px] text-sm text-muted-foreground">Nhận {TYPE_NOTES[c.type]}, không cần danh sách giá trị.</p>}
              </Panel>
        ))}
      </Box>
    </Ground>
  )
}

// ---------- kết quả ----------

const NAMES: Record<string, string> = { docType: 'Loại văn bản', symbolNumber: 'Số ký hiệu', date: 'Ngày', signer: 'Người ký', urgency: 'Độ khẩn', org: 'Cơ quan', unit: 'Đơn vị soạn', kind: 'Đến hay đi', keywords: 'Từ khoá' }
const pick = (item: SearchItem, key: string) => item.output.filters.filter((f) => f.key === key).map((f) => f.value).join(', ')
function dayRange(item: SearchItem) {
  const [a, b] = [pick(item, 'date_gte'), pick(item, 'date_lte')]
  if (!a && !b) return ''
  if (a === b) return vnDate(a)
  if (!a) return `tới ${vnDate(b)}`
  if (!b) return `từ ${vnDate(a)}`
  return `${a.slice(0, 4) === b.slice(0, 4) ? vnDate(a).slice(0, 5) : vnDate(a)} đến ${vnDate(b)}`
}
const meaning = (item: SearchItem, key: string) => (key === 'date' ? dayRange(item) : key === 'kind' ? KINDS[item.output.kind ?? ''] ?? '' : key === 'keywords' ? 'tìm trong nội dung' : pick(item, key))

export function SearchResult({ result, trial }: DataView) {
  const items = result.items ?? []
  const { run, busy } = useWorkspace()
  const [many, setMany] = useState(false)
  const day = String(result.data?.today ?? today())

  if (items.length > 1) {
    const text = (x: SearchItem) => [x.q, KINDS[x.output.kind ?? ''] ?? 'Tất cả', pick(x, 'docType'), [pick(x, 'org'), pick(x, 'unit')].filter(Boolean).join(', '), dayRange(x), [x.output.keywords, pick(x, 'symbolNumber') && `số ${pick(x, 'symbolNumber')}`, pick(x, 'signer') && `người ký ${pick(x, 'signer')}`, pick(x, 'urgency')].filter(Boolean).join(', ')]
    const heads = ['Câu hỏi', 'Đến hay đi', 'Loại văn bản', 'Cơ quan, đơn vị', 'Ngày', 'Từ khoá, số, người ký']
    const download = () => {
      const quote = (v: string) => `"${v.replace(/"/g, '""').replace(/^([=+@-])/, "'$1")}"`
      const link = document.createElement('a')
      link.href = URL.createObjectURL(new Blob([`\ufeff${[heads, ...items.map(text)].map((r) => r.map(quote).join(',')).join('\r\n')}`], { type: 'text/csv' }))
      link.download = 'trat-search.csv'
      link.click()
      URL.revokeObjectURL(link.href)
    }
    return (
      <Ground>
        <div className="flex flex-wrap items-center gap-2.5"><Title className="flex-1">{items.length} câu hỏi</Title><Button onClick={() => setMany(true)}>Thêm câu</Button><Button onClick={download}>Tải bảng</Button></div>
        <Box><Table min={1080} columns={[{ name: heads[0], width: 330 }, { name: heads[1], width: 110 }, { name: heads[2], width: 110 }, { name: heads[3] }, { name: heads[4], width: 180 }, { name: heads[5] }]}>
          {items.map((x) => <Tr key={x.q} onClick={() => run(x.q, { q: x.q, today: day }, {}, true)}>{text(x).map((v, i) => <Td key={i} title={v} kind={i ? undefined : 'strong'}>{v}</Td>)}</Tr>)}
        </Table></Box>
        <p className="text-sm text-muted-foreground">Bấm một câu để mở riêng câu ấy. Cả {items.length} câu mất {msText(trial.ms)}.</p>
        {many && <ManyModal start={items.map((x) => x.q)} onRun={(questions) => run(`${questions.length} câu hỏi`, { questions, today: day })} onClose={() => setMany(false)} />}
      </Ground>
    )
  }

  const item = items[0]
  if (!item) return null
  const rows: [string, string][] = [['Đến hay đi', KINDS[item.output.kind ?? ''] ?? ''], ...(['docType', 'org', 'unit', 'symbolNumber', 'signer', 'urgency'] as const).filter((k) => pick(item, k)).map((k): [string, string] => [NAMES[k], pick(item, k)]),
    ...([['Từ ngày', vnDate(pick(item, 'date_gte'))], ['Đến ngày', vnDate(pick(item, 'date_lte'))]] as [string, string][]).filter(([, v]) => v), ['Từ khoá', item.output.keywords ?? '']]
  // phần của câu không thành bộ lọc nào thì để chữ thường giữa các cụm được tô
  const pieces: { text: string; key?: string }[] = []
  let at = 0
  for (const p of item.parts) {
    if (p.start < at) continue
    if (p.start > at) pieces.push({ text: item.q.slice(at, p.start).trim() })
    pieces.push({ text: item.q.slice(p.start, p.end), key: p.key })
    at = p.end
  }
  if (at < item.q.length) pieces.push({ text: item.q.slice(at).trim() })
  return (
    <Ground narrow>
      <AskBox key={item.q} start={item.q} busy={busy} onAsk={(q) => run(q, { q, today: day }, {}, q !== item.q)} />
      <Box className="flex flex-wrap items-start justify-center gap-x-5 gap-y-8 px-6 py-10">
        {pieces.filter((p) => p.text).map((p, i) => (p.key ? (
          <span key={i} className="flex max-w-full flex-col items-center gap-1.5 text-center">
            <mark className={cx('rounded-lg px-3 py-1 text-[26px] leading-9 font-semibold text-inherit [overflow-wrap:anywhere]', p.key === 'keywords' ? 'bg-muted' : 'bg-mark')}>{p.text}</mark>
            <span className="h-6 w-px bg-foreground" aria-hidden />
            <span className="text-[13px] text-muted-foreground">{NAMES[p.key]}</span>
            <span className="text-base font-semibold">{meaning(item, p.key)}</span>
          </span>
        ) : <span key={i} className="py-1 text-[26px] leading-9 text-muted-foreground">{p.text}</span>))}
      </Box>
      <Box>
        <Panel title="Bộ lọc gửi đi tìm" count={msText(item.ms)}>{rows.map(([name, value]) => <FieldRow key={name} label={name} value={value} missing={name === 'Từ khoá' ? 'không còn từ nào phải tìm' : 'tìm cả văn bản đến và đi'} />)}</Panel>
      </Box>
      <p className="text-sm text-muted-foreground">Tính theo hôm nay là {vnDate(day)}.</p>
    </Ground>
  )
}

