// Màn điền đầu vào của sáu model nhận dữ liệu. Mỗi model một màn riêng vì mỗi việc cần dữ liệu khác nhau.
import { Pencil, Play, Plus, Trash2 } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, type Catalogs, type FileItem, type ModelId, type Shared, type Unit } from '../../api'
import { loaders } from '../../cache'
import { DropZone } from '../../components/DropZone'
import { Box, CheckRow, Chip, DocCard, Group, ListRow, Modal, Muted, Panel, Segment, Select, Table, Td, TextArea, Title, Tr, type DocFacts } from '../../components/kit'
import { Button, Field, IconButton, SearchInput, Spinner } from '../../components/ui'
import { cut, isoDate, num, plain, vnDate } from '../../lib'
import { useLoad } from '../../useLoad'
import type { Bar } from './data'
import { Ground } from './parts'
import { SearchForm } from './search'
import { useWorkspace } from './state'

export type FormProps = { model: ModelId; fresh: boolean; start: Record<string, unknown>; bar: Bar; title: string; onCancel?: () => void }

export function useShared<K extends keyof Shared>(name: K) {
  const load = useLoad(`shared:${name}`, () => api.shared(name))
  async function save(value: Shared[K] | null) {
    try { await api.saveShared(name, value); await load.reload() } catch (error) { toast.error((error as Error).message) }
  }
  return { value: load.data?.value ?? null, changed: !!load.data?.changed, save, error: load.error }
}

export function DataForm(props: FormProps) {
  switch (props.model) {
    case 'trat-classify': return <ClassifyForm {...props} />
    case 'trat-related': return <RelatedForm {...props} />
    case 'trat-route': return <RouteForm {...props} />
    case 'trat-retention': return <RetentionForm {...props} />
    case 'trat-search': return <SearchForm {...props} />
    default: return <DraftForm {...props} />
  }
}

export function RunButton({ onClick, disabled }: { onClick: () => void; disabled?: boolean }) {
  const { busy } = useWorkspace()
  return <Button variant="primary" size="sm" busy={busy} disabled={disabled} onClick={onClick}>{!busy && <Play className="size-3.5 fill-current" aria-hidden />}Chạy</Button>
}
const Cancel = ({ onCancel }: { onCancel?: () => void }) => onCancel ? <Button size="sm" onClick={onCancel}>Về kết quả</Button> : null
const Waiting = () => <Spinner className="mx-auto my-16 size-6" />

// ---------- dán JSON thay cho một danh sách, hay đọc từ tệp .json ----------

export function JsonModal<T>({ title, note, value, check, onSave, onClose }: { title: string; note: string; value: T; check: (value: unknown) => string | null; onSave: (value: T) => void; onClose: () => void }) {
  const [text, setText] = useState(() => JSON.stringify(value, null, 2))
  const [error, setError] = useState<string | null>(null)
  const file = useRef<HTMLInputElement>(null)
  function save() {
    try {
      const parsed = JSON.parse(text) as unknown
      const wrong = check(parsed)
      if (wrong) setError(wrong)
      else { onSave(parsed as T); onClose() }
    } catch (problem) {
      setError(`JSON hỏng: ${(problem as Error).message}`)
    }
  }
  return (
    <Modal title={title} width={680} onClose={onClose} footer={<><Button onClick={() => file.current?.click()}>Lấy từ tệp .json</Button><span className="flex-1" /><Button onClick={onClose}>Thôi</Button><Button variant="primary" onClick={save}>Dùng danh sách này</Button></>}>
      <p className="text-sm text-muted-foreground">{note}</p>
      <textarea aria-label={title} spellCheck={false} className="input measured h-[46vh] resize-none py-2.5 text-[13px] leading-[21px]" value={text} onChange={(event) => { setText(event.target.value); setError(null) }} />
      {error && <p role="alert" className="text-sm font-medium text-primary">{error}</p>}
      <input ref={file} type="file" accept=".json,application/json" hidden onChange={(event) => { event.target.files?.[0]?.text().then(setText); event.target.value = '' }} />
    </Modal>
  )
}
const listOf = (keys: string[]) => (value: unknown) => {
  if (!Array.isArray(value) || !value.length) return 'Cần một danh sách có ít nhất một mục'
  const bad = value.findIndex((x) => !x || typeof x !== 'object' || keys.some((k) => !(k in (x as object))))
  return bad < 0 ? null : `Mục thứ ${bad + 1} thiếu một trong các khoá ${keys.join(', ')}`
}

// ---------- chọn văn bản: lấy một văn bản mẫu hay tự gõ ----------

type Doc = Record<string, string | null | undefined> & { abstract: string }
const dateKey = (doc: Doc) => ('documentDate' in doc ? 'documentDate' : 'date')
const typeKey = (doc: Doc) => ('type' in doc && !('docType' in doc) ? 'type' : 'docType')

function DocModal({ doc, samples, onPick, onClose }: { doc: Doc; samples: Doc[]; onPick: (doc: Doc) => void; onClose: () => void }) {
  const [own, setOwn] = useState<Doc>(doc)
  const [date, setDate] = useState(vnDate(doc[dateKey(doc)]))
  const put = (key: string, value: string) => setOwn({ ...own, [key]: value })
  const text = (key: string, label: string, placeholder: string) => <Field label={label}><input className="input" value={own[key] ?? ''} placeholder={placeholder} onChange={(event) => put(key, event.target.value)} /></Field>
  return (
    <Modal title="Văn bản cần thử" width={760} onClose={onClose} footer={<><Button onClick={onClose}>Thôi</Button><Button variant="primary" disabled={!own.abstract.trim()} onClick={() => { onPick({ ...own, abstract: own.abstract.trim(), [dateKey(own)]: isoDate(date) || null }); onClose() }}>Dùng văn bản này</Button></>}>
      <div>
        <p className="mb-2 text-sm font-semibold">Lấy một văn bản mẫu</p>
        <div className="max-h-52 overflow-y-auto rounded-xl border border-border">
          {samples.map((s, i) => <ListRow key={i} name={cut(s.abstract, 110)} value={s.docType ?? s.type ?? ''} current={s.abstract === own.abstract} onClick={() => { setOwn(s); setDate(vnDate(s[dateKey(s)])) }} />)}
        </div>
      </div>
      <p className="text-sm font-semibold">Hay tự gõ</p>
      <Field label="Trích yếu"><TextArea value={own.abstract} onChange={(event) => put('abstract', event.target.value)} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        {text('symbolNumber', 'Số ký hiệu', '12/QĐ-UBND')}
        {text(typeKey(own), 'Loại văn bản', 'Quyết định')}
        {text('issuingOrg', 'Cơ quan ban hành', 'Bộ Tài chính')}
        <Field label="Ngày ban hành"><input className="input" value={date} placeholder="24/12/2026" onChange={(event) => setDate(event.target.value)} /></Field>
      </div>
    </Modal>
  )
}

export function DocColumn({ label, doc, samples, onPick, children }: { label: string; doc: Doc; samples: Doc[]; onPick?: (doc: Doc) => void; children?: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="w-[340px] shrink-0 max-lg:w-full">
      <Group label={label} action={onPick && <Button size="sm" onClick={() => setOpen(true)}>Đổi</Button>}><DocCard doc={doc as DocFacts} /></Group>
      {children}
      {open && onPick && <DocModal doc={doc} samples={samples} onPick={onPick} onClose={() => setOpen(false)} />}
    </div>
  )
}

// mỗi lần bấm "Văn bản khác" thì mở sẵn một văn bản mẫu chưa thử, để bấm Chạy được ngay
function useExample<T extends Record<string, unknown>>({ model, fresh, start }: FormProps) {
  const examples = useLoad(`examples:${model}`, () => api.examples<T>(model))
  const inputs = useLoad(`inputs:${model}`, () => api.inputs(model))
  const [own, setOwn] = useState<T | null>(fresh ? null : start as T)
  const list = examples.data ?? []
  const pick = own ?? (list.length && inputs.data ? list[inputs.data.length % list.length] : null)
  return { data: pick, list, set: setOwn, error: examples.error }
}

// ---------- trat-related ----------

type Candidate = { id: string; symbolNumber: string; abstract: string; org?: string; date?: string }
function RelatedForm(props: FormProps) {
  const { bar, title, onCancel } = props
  const { data, list, set } = useExample<{ doc: Doc; candidates: Candidate[]; off?: Candidate[] }>(props)
  const { run } = useWorkspace()
  const [json, setJson] = useState(false)
  if (!data) return <>{bar(title, '')}<Ground><Waiting /></Ground></>
  // văn bản bỏ tích giữ ở off để tích lại được; model chỉ nhận candidates
  const all = [...data.candidates, ...(data.off ?? [])].sort((a, b) => a.id.localeCompare(b.id, undefined, { numeric: true }))
  const on = (c: Candidate) => data.candidates.some((x) => x.id === c.id)
  const toggle = (c: Candidate) => set({ ...data, candidates: all.filter((x) => (x.id === c.id ? !on(c) : on(x))), off: all.filter((x) => (x.id === c.id ? on(c) : !on(x))) })
  const go = () => { const { off, ...sent } = data; run(data.doc.symbolNumber || cut(data.doc.abstract, 60), off?.length ? { ...sent, off } : sent) }
  return (
    <>
      {bar(title, props.fresh ? 'chưa chạy' : '', <Cancel onCancel={onCancel} />, <RunButton onClick={go} disabled={!data.candidates.length} />)}
      <Ground>
        <Title>Văn bản nào liên quan tới văn bản này?</Title>
        <div className="flex gap-6 max-lg:flex-col">
          <DocColumn label="Đang xem" doc={data.doc} samples={list.map((x) => x.doc)} onPick={(doc) => set({ ...(list.find((x) => x.doc === doc) ?? data), doc })}>
            <p className="mt-3 text-sm leading-[22px] text-muted-foreground">Trát chấm từng cặp trích yếu, chọn nhiều nhất 5 văn bản.</p>
          </DocColumn>
          <Group className="flex-1" label={`Tìm trong ${data.candidates.length} văn bản`} action={<Button size="sm" onClick={() => setJson(true)}>Dán JSON</Button>}>
            <Box>{all.map((c) => <CheckRow key={c.id} on={on(c)} title={<><span className="measured text-[13px]">{c.symbolNumber}</span>  {c.abstract}</>} sub={[c.org, vnDate(c.date)].filter(Boolean).join(', ')} onChange={() => toggle(c)} />)}</Box>
          </Group>
        </div>
      </Ground>
      {json && <JsonModal title="Danh sách văn bản để tìm" note="Mỗi mục cần id, symbolNumber, abstract; org và date để hiện cho dễ đọc." value={all} check={listOf(['id', 'abstract'])} onSave={(candidates) => set({ ...data, candidates, off: [] })} onClose={() => setJson(false)} />}
    </>
  )
}

// ---------- trat-route ----------

function UnitModal({ unit, onSave, onDelete, onClose }: { unit: Unit | null; onSave: (unit: Unit) => void; onDelete?: () => void; onClose: () => void }) {
  const [u, setU] = useState<Unit>(unit ?? { id: `u${Date.now().toString(36)}`, type: 'UNIT', name: '', duties: '' })
  return (
    <Modal title={unit ? 'Sửa nơi nhận' : 'Thêm nơi nhận'} width={560} onClose={onClose}
      footer={<>{onDelete && <Button variant="danger" onClick={() => { onDelete(); onClose() }}>Bỏ khỏi danh sách</Button>}<span className="flex-1" /><Button onClick={onClose}>Thôi</Button><Button variant="primary" disabled={!u.name.trim() || !u.duties.trim()} onClick={() => { onSave(u); onClose() }}>Lưu</Button></>}>
      <Field label="Tên"><input autoFocus className="input" value={u.name} onChange={(event) => setU({ ...u, name: event.target.value })} /></Field>
      <Field label="Chức năng, nhiệm vụ"><TextArea min={5} value={u.duties} onChange={(event) => setU({ ...u, duties: event.target.value })} /></Field>
    </Modal>
  )
}

function RouteForm(props: FormProps) {
  const { bar, title, onCancel, fresh } = props
  const { data, list, set } = useExample<{ doc: Doc; candidates?: Unit[] }>(props)
  const units = useShared('units')
  const { run } = useWorkspace()
  const [edit, setEdit] = useState<Unit | 'new' | 'json' | null>(null)
  if (!data || !units.value) return <>{bar(title, '')}<Ground><Waiting /></Ground></>
  const all = units.value
  return (
    <>
      {bar(title, fresh ? 'chưa chạy' : '', <Cancel onCancel={onCancel} />, <RunButton onClick={() => run(cut(data.doc.abstract, 60), { doc: data.doc })} />)}
      <Ground>
        <Title>Văn bản này nên giao cho ai?</Title>
        <div className="flex gap-6 max-lg:flex-col">
          <DocColumn label="Văn bản đến" doc={data.doc} samples={list.map((x) => x.doc)} onPick={(doc) => set({ doc })} />
          <Group className="flex-1" label={`${all.length} nơi có thể nhận`} action={<>{units.changed && <Button size="sm" onClick={() => units.save(null)}>Về bộ mẫu</Button>}<Button size="sm" onClick={() => setEdit('new')}>Thêm nơi nhận</Button><Button size="sm" onClick={() => setEdit('json')}>Dán JSON</Button></>}>
            <Box><Table min={560} columns={[{ name: 'Tên', width: 220 }, { name: 'Chức năng, nhiệm vụ' }, { name: '', width: 56 }]}>
              {all.map((u) => <Tr key={u.id} onClick={() => setEdit(u)}><Td kind="strong">{u.name}</Td><Td kind="muted" title={u.duties}>{u.duties}</Td><Td right><Pencil className="ml-auto size-4 text-muted-foreground" aria-label={`Sửa ${u.name}`} /></Td></Tr>)}
            </Table></Box>
          </Group>
        </div>
      </Ground>
      {edit === 'json' && <JsonModal title="Danh sách nơi nhận" note="Mỗi mục cần id, name và duties (chức năng, nhiệm vụ). Danh sách này dùng chung cho mọi văn bản thử." value={all} check={listOf(['id', 'name', 'duties'])} onSave={units.save} onClose={() => setEdit(null)} />}
      {edit && edit !== 'json' && <UnitModal unit={edit === 'new' ? null : edit} onClose={() => setEdit(null)} onDelete={edit === 'new' || all.length < 2 ? undefined : () => units.save(all.filter((u) => u.id !== edit.id))}
        onSave={(u) => units.save(edit === 'new' ? [...all, u] : all.map((x) => (x.id === u.id ? u : x)))} />}
    </>
  )
}

// ---------- trat-retention ----------

function RetentionForm(props: FormProps) {
  const { bar, title, onCancel, fresh } = props
  const { data, list, set } = useExample<{ doc: Doc }>(props)
  const periods = useShared('periods')
  const { run } = useWorkspace()
  const [json, setJson] = useState(false)
  const [find, setFind] = useState('')
  if (!data || !periods.value) return <>{bar(title, '')}<Ground><Waiting /></Ground></>
  const all = periods.value
  const wanted = plain(find.trim())
  const seen = wanted ? all.filter((p) => plain(`${p.name} ${p.years}`).includes(wanted)) : all
  const groups = [...new Set(seen.map((p) => p.group))]
  return (
    <>
      {bar(title, fresh ? 'chưa chạy' : '', <Cancel onCancel={onCancel} />, <RunButton onClick={() => run(cut(data.doc.abstract, 60), { doc: data.doc })} />)}
      <Ground>
        <Title>Văn bản này phải lưu bao lâu?</Title>
        <div className="flex gap-6 max-lg:flex-col">
          <DocColumn label="Văn bản" doc={data.doc} samples={list.map((x) => x.doc)} onPick={(doc) => set({ doc })} />
          <Group className="flex-1" label={`Bảng thời hạn${periods.changed ? '' : ' mẫu'}, ${num(all.length)} mục`} action={<>{periods.changed && <Button size="sm" onClick={() => periods.save(null)}>Về bảng mẫu</Button>}<Button size="sm" onClick={() => setJson(true)}>Dùng bảng khác</Button></>}>
            <SearchInput className="mb-3" aria-label="Tìm trong bảng thời hạn" placeholder="Tìm trong bảng thời hạn" value={find} onChange={(event) => setFind(event.target.value)} />
            {!seen.length ? <Box className="px-5 py-8 text-muted-foreground">Không có mục nào khớp với “{find}”.</Box> : (
              <Box key={wanted ? 'found' : 'all'}>{groups.map((g) => {
                const items = seen.filter((p) => p.group === g)
                return <Panel key={g} title={<span className="block max-w-[52ch] truncate" title={g}>{g}</span>} count={`${items.length} mục`} defaultOpen={!!wanted}>{items.map((p) => <ListRow key={p.id} name={p.name} value={p.years} />)}</Panel>
              })}</Box>
            )}
          </Group>
        </div>
      </Ground>
      {json && <JsonModal title="Bảng thời hạn lưu trữ" note="Mỗi mục cần id, group (nhóm hồ sơ), name (tên hồ sơ) và years (thời hạn). Bảng này dùng chung cho mọi văn bản thử." value={all} check={listOf(['id', 'group', 'name', 'years'])} onSave={periods.save} onClose={() => setJson(false)} />}
    </>
  )
}

// ---------- trat-classify ----------

const CATALOGS: [keyof Catalogs, string][] = [['docTypes', 'Loại văn bản'], ['fields', 'Lĩnh vực']]

export function CatalogEditor({ onDone }: { onDone: () => void }) {
  const { value, save, changed } = useShared('catalogs')
  const [kind, setKind] = useState<keyof Catalogs>('fields')
  const [text, setText] = useState('')
  const [paste, setPaste] = useState<string | null>(null)
  if (!value) return <Ground><Waiting /></Ground>
  const items = value[kind]
  const add = () => { const next = text.trim(); if (next && !items.includes(next)) save({ ...value, [kind]: [...items, next] }); setText('') }
  const name = CATALOGS.find(([k]) => k === kind)![1]
  return (
    <Ground narrow>
      <div className="flex flex-wrap items-center gap-2.5">
        <Title className="flex-1">Danh mục của cơ quan</Title>
        {changed && <Button onClick={() => save(null)}>Về bộ mẫu</Button>}
        <Button onClick={() => setPaste(items.join('\n'))}>Dán cả danh sách</Button>
        <Button variant="primary" onClick={onDone}>Xong</Button>
      </div>
      <div className="flex items-start gap-5 max-md:flex-col">
        <Box className="w-60 shrink-0">{CATALOGS.map(([k, label]) => <ListRow key={k} name={`${label}, ${value[k].length} mục`} current={k === kind} onClick={() => setKind(k)} />)}</Box>
        <Box className="w-full flex-1">
          {items.map((item) => (
            <div key={item} className="flex items-center border-b border-border py-1.5 pr-2 pl-5"><span className="flex-1 text-sm">{item}</span><IconButton label={`Bỏ ${item}`} disabled={items.length < 2} onClick={() => save({ ...value, [kind]: items.filter((x) => x !== item) })}><Trash2 className="size-4" aria-hidden /></IconButton></div>
          ))}
          <form className="flex gap-2 px-4 py-3" onSubmit={(event) => { event.preventDefault(); add() }}>
            <input aria-label={`Thêm vào ${name}`} placeholder={`Thêm vào ${name.toLowerCase()}`} className="input" value={text} onChange={(event) => setText(event.target.value)} />
            <Button type="submit" variant="primary" disabled={!text.trim()}>Thêm</Button>
          </form>
        </Box>
      </div>
      {paste !== null && (
        <Modal title={`${name}, mỗi dòng một mục`} width={520} onClose={() => setPaste(null)} footer={<><Button onClick={() => setPaste(null)}>Thôi</Button><Button variant="primary" disabled={!paste.trim()} onClick={() => { save({ ...value, [kind]: [...new Set(paste.split('\n').map((x) => x.trim()).filter(Boolean))] }); setPaste(null) }}>Dùng danh sách này</Button></>}>
          <textarea aria-label="Danh sách" className="input h-[44vh] resize-none py-2.5 leading-6" value={paste} onChange={(event) => setPaste(event.target.value)} />
        </Modal>
      )}
    </Ground>
  )
}

function ClassifyForm({ model, bar, title, start, onCancel, fresh }: FormProps) {
  const { value: catalogs } = useShared('catalogs')
  const examples = useLoad(`examples:${model}`, () => api.examples<{ abstract: string }>(model))
  const files = useLoad<FileItem[]>('files', loaders.files)
  const { run } = useWorkspace()
  const [abstract, setAbstract] = useState(String(start.abstract ?? ''))
  const [fileId, setFileId] = useState(start.file_id as string | undefined)
  const [lists, setLists] = useState(false)
  const [busy, setBusy] = useState(false)
  const file = files.data?.find((f) => f.id === fileId)
  async function upload(list: File[]) {
    if (!list.length) return
    setBusy(true)
    try { const [saved] = await api.upload(list.slice(0, 1)); await files.reload(); setFileId(saved.id) } catch (error) { toast.error((error as Error).message) } finally { setBusy(false) }
  }
  if (lists) return <>{bar('Danh mục', '')}<CatalogEditor onDone={() => setLists(false)} /></>
  return (
    <>
      {bar(title, fresh ? 'chưa chạy' : '', <Cancel onCancel={onCancel} />, <RunButton disabled={!abstract.trim() && !file} onClick={() => run(cut(abstract, 60) || file!.name, { abstract: abstract.trim(), ...(file ? { file_id: file.id } : {}) })} />)}
      <div className="min-h-0 flex-1 overflow-y-auto bg-muted px-6 py-10">
        <div className="mx-auto max-w-[880px] space-y-7">
          <Title>Văn bản đang soạn nói về việc gì?</Title>
          <Group label="Trích yếu">
            <TextArea autoFocus min={2} placeholder="V/v mua sắm máy quét tài liệu" value={abstract} onChange={(event) => setAbstract(event.target.value)} />
            {!abstract && !!examples.data?.length && <div className="mt-2.5 flex flex-wrap items-center gap-2"><Muted>Thử với</Muted>{examples.data.map((x) => <Chip key={x.abstract} onClick={() => setAbstract(x.abstract)}>{cut(x.abstract, 46)}</Chip>)}</div>}
          </Group>
          <Group label="Dự thảo" meta="Không bắt buộc">
            {file ? <Box className="flex items-center gap-3 px-5 py-4"><span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold">{file.name}</span><Muted>{file.pages} trang</Muted></span><Button size="sm" onClick={() => setFileId(undefined)}>Bỏ dự thảo</Button></Box> : (
              <>
                <DropZone single className="h-[120px]" title="Thả dự thảo nếu đã có" sub="Không có thì Trát chỉ đọc trích yếu" busy={busy} onFiles={upload} />
                {!!files.data?.length && <div className="mt-2.5 flex items-center gap-2.5"><Muted>hay lấy tệp đã tải lên</Muted><Select size="sm" label="Tệp đã tải lên" value="" options={[{ id: '', name: 'Chọn tệp' }, ...files.data.map((f) => ({ id: f.id, name: f.name, meta: `${f.pages} trang` }))]} onChange={(id) => setFileId(id || undefined)} /></div>}
              </>
            )}
          </Group>
          <Group label="Chọn trong danh mục" action={<Button size="sm" onClick={() => setLists(true)}>Sửa danh mục</Button>}>
            <Box>{CATALOGS.map(([key, name]) => <div key={key} className="flex gap-4 border-b border-border px-5 py-3 last:border-b-0"><Muted className="w-28 shrink-0 leading-[22px]">{name}</Muted><span className="leading-[22px]">{catalogs?.[key].join(', ')}</span></div>)}</Box>
          </Group>
        </div>
      </div>
    </>
  )
}

// ---------- trat-draft ----------

type Reference = { symbolNumber: string; abstract: string; text: string }
type Draft = { docType: string; abstract: string; purpose: string; length: 'SHORT' | 'MEDIUM' | 'FULL'; orgName?: string; recipients: string[]; references?: Reference[]; pool?: Reference[] }
const LENGTHS: { id: Draft['length']; name: string }[] = [{ id: 'SHORT', name: 'Ngắn' }, { id: 'MEDIUM', name: 'Vừa' }, { id: 'FULL', name: 'Dài' }]

function DraftForm(props: FormProps) {
  const { model, bar, title, start, onCancel, fresh } = props
  const examples = useLoad(`examples:${model}`, () => api.examples<Draft>(model))
  const { value: catalogs } = useShared('catalogs')
  const { run } = useWorkspace()
  const [d, setD] = useState<Draft>({ docType: 'Công văn', abstract: '', purpose: '', length: 'MEDIUM', recipients: [], references: [], ...start })
  const [to, setTo] = useState(d.recipients.join(', '))
  const pool = d.pool ?? d.references ?? []
  const types = [...new Set([d.docType, ...(catalogs?.docTypes ?? [])])]
  const example = (x: Draft) => { setD({ ...x, pool: x.references ?? [], references: (x.references ?? []).slice(0, 1) }); setTo(x.recipients.join(', ')) }
  const go = () => {
    const recipients = to.split(/[,;]/).map((x) => x.trim()).filter(Boolean)
    run(cut(d.abstract.replace(/^v\/v\s+/i, '').replace(/^./, (c) => c.toUpperCase()), 60), { ...d, recipients })
  }
  return (
    <>
      {bar(title, fresh ? 'chưa chạy' : '', <Cancel onCancel={onCancel} />, <RunButton disabled={!d.abstract.trim()} onClick={go} />)}
      <Ground narrow>
        <Title>Cần soạn văn bản gì?</Title>
        {!d.abstract && !!examples.data?.length && <div className="flex flex-wrap items-center gap-2"><Muted>Thử với</Muted>{examples.data.map((x) => <Chip key={x.abstract} onClick={() => example(x)}>{cut(x.abstract.replace(/^v\/v\s+/i, ''), 46)}</Chip>)}</div>}
        <div className="grid gap-x-8 gap-y-5 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
          <div className="space-y-5">
            <Group label="Trích yếu"><TextArea autoFocus value={d.abstract} placeholder="V/v tiếp tục rà soát, xử lý bãi trông giữ xe" onChange={(event) => setD({ ...d, abstract: event.target.value })} /></Group>
            <Group label="Ý cần viết" meta="Bỏ trống thì Trát tự đề xuất"><TextArea min={7} value={d.purpose} placeholder="Ai làm việc gì, hạn tới ngày nào" onChange={(event) => setD({ ...d, purpose: event.target.value })} /></Group>
          </div>
          <div className="space-y-5">
            <Group label="Loại văn bản"><Select label="Loại văn bản" className="w-full" value={d.docType} options={types.map((x) => ({ id: x, name: x }))} onChange={(docType) => setD({ ...d, docType })} /></Group>
            <Group label="Cơ quan soạn"><input aria-label="Cơ quan soạn" className="input" value={d.orgName ?? ''} placeholder="Văn phòng Chính phủ" onChange={(event) => setD({ ...d, orgName: event.target.value })} /></Group>
            <Group label="Gửi" meta="cách nhau bằng dấu phẩy"><input aria-label="Nơi nhận" className="input" value={to} placeholder="Bộ Xây dựng, Bộ Tài chính" onChange={(event) => setTo(event.target.value)} /></Group>
            <Group label="Độ dài"><Segment fill label="Độ dài" className="bg-background" value={d.length} onChange={(length) => setD({ ...d, length })} items={LENGTHS} /></Group>
            {pool.length > 0 && (
              <Group label="Viết theo mẫu của" meta="Chọn một">
                <Box>{pool.map((x) => { const on = d.references?.[0]?.symbolNumber === x.symbolNumber; return <CheckRow key={x.symbolNumber} on={on} title={x.symbolNumber} sub={x.abstract} onChange={() => setD({ ...d, pool, references: on ? [] : [x] })} /> })}</Box>
              </Group>
            )}
            <ReferenceAdd onAdd={(x) => setD({ ...d, pool: [...pool, x], references: [x] })} />
          </div>
        </div>
      </Ground>
    </>
  )
}

function ReferenceAdd({ onAdd }: { onAdd: (reference: Reference) => void }) {
  const [open, setOpen] = useState<Reference | null>(null)
  return (
    <>
      <Button size="sm" onClick={() => setOpen({ symbolNumber: '', abstract: '', text: '' })}><Plus className="size-4" aria-hidden />Thêm văn bản mẫu</Button>
      {open && (
        <Modal title="Văn bản để viết theo" width={620} onClose={() => setOpen(null)} footer={<><Button onClick={() => setOpen(null)}>Thôi</Button><Button variant="primary" disabled={!open.symbolNumber.trim() || !open.text.trim()} onClick={() => { onAdd(open); setOpen(null) }}>Dùng văn bản này</Button></>}>
          <Field label="Số ký hiệu"><input autoFocus className="input" value={open.symbolNumber} onChange={(event) => setOpen({ ...open, symbolNumber: event.target.value })} /></Field>
          <Field label="Trích yếu"><input className="input" value={open.abstract} onChange={(event) => setOpen({ ...open, abstract: event.target.value })} /></Field>
          <Field label="Chữ của văn bản"><textarea className="input h-56 resize-none py-2.5 leading-[22px]" value={open.text} onChange={(event) => setOpen({ ...open, text: event.target.value })} /></Field>
        </Modal>
      )}
    </>
  )
}
