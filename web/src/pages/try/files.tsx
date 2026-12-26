// Màn chọn trước khi chạy và màn kết quả của năm model đọc tệp (Figma: Flow 01, 02, 04, 05, 06). Trang giấy bên trái, kết quả bên phải; rê chuột bên này thì
// chỗ tương ứng bên kia sáng lên, bấm một dòng thì sổ ra mảnh trang và ô sửa để đối chiếu.
import { useMemo, useState } from 'react'
import { toast } from 'sonner'
import { api, pageUrl, type FileItem, type Mark, type ModelId, type Region, type Suggested, type TemplateField } from '../../api'
import { copyText } from '../../components/Json'
import { Box, FieldRow, Group, Muted, OptionCard, Panel, Quote, Segment, Title } from '../../components/kit'
import { Crop, Paper } from '../../components/Paper'
import { Button, cx, Spinner } from '../../components/ui'
import { secs, vnDate } from '../../lib'
import { useLoad } from '../../useLoad'
import { Pane } from './parts'
import { SignResult } from './sign'
import { EXTRACT_GROUPS, shown, type FileView } from './state'
import { blankTemplate, countFields, TemplateEditor } from './template'

const LAST_TEMPLATE = 'trat.try.template'
const MAX_SIGN_PAGES = 6

export const needsSetup = (model: ModelId, file: FileItem | null) => !!file && (model === 'trat-form' || (model === 'trat-sign-layout' && file.pages > 1))
export const defaultOptions = (model: ModelId, file: FileItem | null): Record<string, unknown> => (model === 'trat-sign-layout' && file ? { pages: [...new Set([0, file.pages - 1])] } : {})

// onEditing: đang sửa khuôn thì trang cất nút Chạy đi, để không ai chạy với khuôn chưa lưu
export function FileSetup(props: { model: ModelId; file: FileItem; options: Record<string, unknown>; setOptions: (options: Record<string, unknown>) => void; onEditing: (on: boolean) => void }) {
  return props.model === 'trat-form' ? <TemplateSetup {...props} /> : <PageSetup {...props} />
}

function PageSetup({ file, options, setOptions }: { file: FileItem; options: Record<string, unknown>; setOptions: (options: Record<string, unknown>) => void }) {
  const chosen = (options.pages as number[] | undefined) ?? []
  function toggle(n: number) {
    const next = chosen.includes(n) ? chosen.filter((x) => x !== n) : [...chosen, n].sort((a, b) => a - b)
    if (!next.length) return
    if (next.length > MAX_SIGN_PAGES) { toast(`Mỗi lần gửi nhiều nhất ${MAX_SIGN_PAGES} trang`); return }
    setOptions({ ...options, pages: next })
  }
  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-muted px-6 py-10">
      <div className="mx-auto max-w-[960px] space-y-7">
        <Title>Tìm chỗ ký trên những trang nào?</Title>
        <Group label="Trang gửi cho model" meta="Trang đầu có số, ngày; trang cuối có chữ ký">
          <Box className="flex flex-wrap gap-x-[22px] gap-y-5 px-6 py-5">
            {Array.from({ length: file.pages }, (_, n) => {
              const on = chosen.includes(n)
              return (
                <button key={n} type="button" role="checkbox" aria-checked={on} aria-label={`Trang ${n + 1}`} onClick={() => toggle(n)} className="press text-center focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-primary">
                  <span className={cx('block h-[184px] w-[130px] overflow-hidden rounded-md bg-white', on ? 'outline-2 outline-primary' : 'outline-1 outline-border')}>
                    <img src={pageUrl(file, n)} alt="" loading="lazy" className="w-full" />
                  </span>
                  <span className={cx('mt-2 block text-[13px]', on ? 'font-semibold' : 'text-muted-foreground')}>Trang {n + 1}</span>
                </button>
              )
            })}
          </Box>
        </Group>
      </div>
    </div>
  )
}

function TemplateSetup({ options, setOptions, onEditing }: { options: Record<string, unknown>; setOptions: (options: Record<string, unknown>) => void; onEditing: (on: boolean) => void }) {
  const { data, reload } = useLoad('shared:templates', () => api.shared('templates'))
  const [editing, edit] = useState<string | null>(null)
  const setEditing = (id: string | null) => { edit(id); onEditing(id !== null) }
  const templates = data?.value ?? []
  const remembered = localStorage.getItem(LAST_TEMPLATE)
  const id = (options.template as string | undefined) ?? templates.find((t) => t.id === remembered)?.id ?? templates[0]?.id
  const pick = (next: string) => { localStorage.setItem(LAST_TEMPLATE, next); setOptions({ ...options, template: next }) }
  if (id && options.template !== id) queueMicrotask(() => setOptions({ ...options, template: id }))
  if (!data) return <div className="grid flex-1 place-items-center bg-muted"><Spinner className="size-6" /></div>
  const now = templates.find((t) => t.id === id)

  if (editing !== null) {
    const start = templates.find((t) => t.id === editing) ?? blankTemplate()
    return (
      <TemplateEditor start={start} fresh={!templates.some((t) => t.id === start.id)} onCancel={() => setEditing(null)}
        onSave={async (next) => {
          await api.saveShared('templates', templates.some((t) => t.id === next.id) ? templates.map((t) => (t.id === next.id ? next : t)) : [...templates, next])
          await reload()
          pick(next.id)
          setEditing(null)
        }}
        onDelete={async () => {
          await api.saveShared('templates', templates.filter((t) => t.id !== editing))
          setOptions({ ...options, template: undefined })
          await reload()
          setEditing(null)
        }} />
    )
  }
  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-muted px-6 py-10">
      <div className="mx-auto max-w-[880px] space-y-7">
        <Title>Điền theo khuôn nào?</Title>
        <div className="grid gap-4 sm:grid-cols-3">
          {templates.map((t) => <OptionCard key={t.id} title={t.name} sub={countFields(t)} selected={t.id === id} onClick={() => pick(t.id)} />)}
          <OptionCard title="Khuôn mới" sub="Tự đặt trường hay dán JSON schema" onClick={() => setEditing('')} />
        </div>
        {now && (
          <Group label="Các trường sẽ điền" action={<Button size="sm" onClick={() => setEditing(now.id)}>Sửa khuôn</Button>}>
            <Box>
              {now.groups.map((group, i) => (
                <div key={i} className="flex gap-4 border-b border-border px-5 py-3 last:border-b-0">
                  <span className="w-36 shrink-0 text-[13px] leading-[22px] text-muted-foreground">{group.title}</span>
                  <span className="text-[15px] leading-[22px] font-medium">{group.key && 'Danh sách, mỗi mục có '}{group.fields.map((f, k) => (k || group.key ? f.name.toLowerCase() : f.name)).join(', ')}</span>
                </div>
              ))}
            </Box>
          </Group>
        )}
      </div>
    </div>
  )
}

// ---------- đối chiếu một giá trị ----------

// Chữ để nguyên rồi bấm nút thì là khớp, sửa chữ rồi bấm thì là lưu chỗ sửa; "Sai" dành cho lúc giá trị không có trên trang hay chưa biết sửa thành gì
function Verify({ url, spots, reason, value, mark, onMark, onNext, placeLabel }: {
  url: (page: number) => string; spots: Region[]; reason?: string; value: string; mark?: Mark; onMark: (mark: Mark | null) => void; onNext?: () => void; placeLabel?: string
}) {
  const [text, setText] = useState(mark?.value ?? value)
  const changed = text.trim() !== value.trim()
  const save = () => { onMark(changed ? { verdict: 'wrong', value: text.trim() } : { verdict: 'ok', value: null }); onNext?.() }
  return (
    <>
      {spots.length > 0 ? spots.map((spot, i) => <Crop key={i} url={url(spot.page)} box={spot.box} />) : placeLabel && <p className="text-[13px] text-muted-foreground">{placeLabel}</p>}
      {reason && <p className="flex gap-4"><Muted className="shrink-0">Vì sao chọn</Muted><span className="text-sm font-medium">{reason}</span></p>}
      <form className="flex flex-wrap items-center gap-2" onSubmit={(event) => { event.preventDefault(); save() }}>
        <input aria-label="Giá trị" className="input min-w-[200px] flex-1" value={text} onChange={(event) => setText(event.target.value)} />
        <Button type="submit" variant="primary">{changed ? 'Lưu chỗ sửa' : 'Khớp'}{onNext && ', sang dòng sau'}</Button>
        {!onNext && <Button onClick={() => onMark({ verdict: 'wrong', value: null })}>Sai</Button>}
        {mark && <Button variant="ghost" onClick={() => { setText(value); onMark(null) }}>Bỏ chấm</Button>}
      </form>
    </>
  )
}

// khoá có @ là lời chấm ở màn so hai lần chạy, không phải soát kết quả
const checked = (marks: Record<string, Mark>) => { const n = Object.keys(marks).filter((k) => !k.includes('@')).length; return n ? `đã soát ${n}` : null }

export function FileResult(view: FileView) {
  switch (view.trial.model) {
    case 'trat-ocr': return <OcrResult {...view} />
    case 'trat-extract': return <ExtractResult {...view} />
    case 'trat-summary': return <SummaryResult {...view} />
    case 'trat-form': return <FormResult {...view} />
    default: return <SignResult {...view} />
  }
}

// open: dòng đang mở để đối chiếu; không rê chuột vào đâu thì chỗ của dòng ấy trên trang vẫn sáng
function Split({ view, marks, quiet, children, onPick, open }: { view: FileView; marks: Region[]; open: string | null; quiet?: boolean; children: React.ReactNode; onPick?: (key: string) => void }) {
  return (
    <div className="flex min-h-0 flex-1 max-lg:flex-col">
      <Paper url={pageUrl(view.file, view.page)} alt={`Trang ${view.page + 1} của ${view.file.name}`} page={view.page} pages={view.file.pages} onPage={view.setPage}
        marks={marks.filter((m) => m.page === view.page)} quiet={quiet} active={view.active ?? open} onActive={view.setActive} onPick={onPick} />
      {children}
    </div>
  )
}

// ---------- trat-ocr ----------

function OcrResult(view: FileView) {
  const { trial, result, page, active, setActive, mark } = view
  const [order, setOrder] = useState<'page' | 'weak'>('page')
  const [open, setOpen] = useState<string | null>(null)
  const now = result.pages?.find((p) => p.page === page)
  const regions = result.regions ?? []
  const lines = useMemo(() => {
    const rows = (now?.lines ?? []).map((line, i) => ({ ...line, key: `line-${page}-${i}`, n: i + 1 }))
    return order === 'weak' ? rows.sort((a, b) => a.score - b.score) : rows
  }, [now, page, order])
  const running = trial.status === 'running'
  const read = result.pages?.length ?? 0
  const next = (key: string) => { const at = lines.findIndex((l) => l.key === key); setOpen(lines[at + 1]?.key ?? null) }
  return (
    <Split view={view} marks={regions} open={open} quiet onPick={setOpen}>
      <Pane title="Chữ đọc được" facts={[now && `${now.lines.length} dòng`, now && secs(now.seconds), checked(trial.marks)]}>
        {(running || trial.status === 'stopped') && (
          <p role="status" className="flex items-center gap-2.5 border-b border-border bg-card px-5 py-2.5 text-[13px]">
            {running && <Spinner className="text-primary" />}{running ? `Đã đọc ${read} trên ${view.file.pages} trang` : `Đã dừng, đọc được ${read} trên ${view.file.pages} trang`}
          </p>
        )}
        {!now ? <p className="px-5 py-12 text-center text-muted-foreground">{running ? 'Trát chưa đọc tới trang này.' : 'Lần chạy này không đọc trang này.'}</p>
          : !now.lines.length ? <p className="px-5 py-12 text-center text-muted-foreground">Trang này không có chữ nào.</p> : (
            <>
              <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2 border-b border-border bg-background px-5 py-3">
                <Segment label="Thứ tự dòng" value={order} onChange={setOrder} items={[{ id: 'page', name: 'Theo thứ tự trang' }, { id: 'weak', name: 'Chắc ít nhất trước' }]} />
                <Button size="sm" onClick={() => copyText([...(result.pages ?? [])].sort((a, b) => a.page - b.page).map((p) => p.text).join('\n\n'), read > 1 ? `Đã chép chữ của ${read} trang` : 'Đã chép')}>Chép tất cả</Button>
              </div>
              {lines.map((line) => {
                const m = trial.marks[line.key]
                return (
                  <FieldRow key={line.key} narrow label={<span className="measured">{line.n}</span>} value={m?.value ?? line.text} score={line.score} verdict={m?.verdict} active={active === line.key} open={open === line.key}
                    onHover={(on) => setActive(on ? line.key : null)} onClick={() => setOpen(open === line.key ? null : line.key)}>
                    <Verify url={(n) => pageUrl(view.file, n)} spots={regions.filter((r) => r.key === line.key)} value={line.text} mark={m} onMark={(v) => mark(line.key, v)} onNext={() => next(line.key)} />
                  </FieldRow>
                )
              })}
            </>
          )}
      </Pane>
    </Split>
  )
}

// ---------- trat-extract ----------

function ExtractResult(view: FileView) {
  const { trial, result, active, setActive, setPage, mark } = view
  const [open, setOpen] = useState<string | null>(null)
  const output = result.output as Record<string, Suggested>
  const regions = result.regions ?? []
  const all = EXTRACT_GROUPS.flatMap(([, fields]) => fields)
  const found = all.filter(([key]) => output[key]).length
  function pick(key: string) {
    const spot = regions.find((r) => r.key === key)
    if (spot) setPage(spot.page)
    setOpen(open === key ? null : key)
  }
  return (
    <Split view={view} marks={regions} open={open} onPick={pick}>
      <Pane title="Kết quả" facts={[`${found} trên ${all.length} trường`, secs(result.steps.at(-1)?.seconds ?? 0), checked(trial.marks)]}>
        {EXTRACT_GROUPS.map(([title, fields]) => (
          <Panel key={title} title={title}>
            {fields.map(([key, label]) => {
              const field = output[key]
              const value = shown(key, field?.value)
              const m = trial.marks[key]
              return (
                <FieldRow key={key} label={label} value={m?.value ?? value} score={field?.confidence} verdict={m?.verdict} active={active === key} open={open === key} onHover={(on) => setActive(on ? key : null)} onClick={() => pick(key)}>
                  <Verify url={(n) => pageUrl(view.file, n)} spots={regions.filter((r) => r.key === key)} reason={field?.reason} value={value ?? ''} mark={m} onMark={(v) => mark(key, v)}
                    placeLabel={value ? 'Giá trị này không nằm nguyên văn trên trang.' : 'Trát không thấy trường này. Văn bản có ghi thì gõ vào đây.'} />
                </FieldRow>
              )
            })}
          </Panel>
        ))}
      </Pane>
    </Split>
  )
}

// ---------- trat-summary ----------

type Action = { text: string; deadline: string | null }
type Summary = { summary: string; keyPoints: string[]; actions: Action[] }

// câu trong văn bản nêu hạn của một việc: từ dấu chấm hay chấm phẩy trước đó tới hết câu
function sentenceOf(text: string, deadline: string) {
  const [y, m, d] = deadline.split('-').map(Number)
  const flat = text.replace(/\s+/g, ' ')
  const at = flat.search(new RegExp(`(ngày\\s*)?0?${d}\\s*(tháng|/|-|\\.)\\s*0?${m}\\s*(năm|/|-|\\.)\\s*${y}`, 'i'))
  if (at < 0) return null
  const from = Math.max(flat.lastIndexOf('. ', at), flat.lastIndexOf('; ', at), at - 400)
  const end = flat.slice(at + 8).search(/[.;](\s|$|\/)/)
  return flat.slice(from + (from > 0 ? 2 : 0), end < 0 ? at + 40 : at + 8 + end + 1).trim()
}

// việc tách ra bắt đầu bằng cơ quan thực hiện, sau đó là "chủ trì", "chỉ đạo" hay dấu hai chấm
function splitActor(text: string): [string | null, string] {
  const at = Math.min(...[':', ' chủ trì', ' chỉ đạo'].map((w) => text.indexOf(w)).map((i) => (i > 0 ? i : Infinity)))
  if (!Number.isFinite(at) || at > 110) return [null, text]
  const rest = text.slice(at).replace(/^[: ]+/, '')
  return [text.slice(0, at), rest.charAt(0).toUpperCase() + rest.slice(1)]
}

function SummaryResult(view: FileView) {
  const { trial, result, active, setActive, setPage, mark } = view
  const [open, setOpen] = useState<string | null>(null)
  const [board, setBoard] = useState(false)
  const output = result.output as unknown as Summary
  const regions = result.regions ?? []
  const actions = output.actions.map((a, i) => ({ ...a, key: `action-${i}` })).sort((a, b) => (a.deadline ?? '9').localeCompare(b.deadline ?? '9'))
  const first = actions[0]?.deadline
  const total = (trial.ms ?? 0) / 1000

  if (board) {
    const days = [...new Set(actions.map((a) => a.deadline))]
    return (
      <div className="min-h-0 flex-1 overflow-y-auto bg-muted px-8 py-7">
        <div className="mx-auto max-w-[1240px]">
          <div className="flex flex-wrap items-center gap-3">
            <Title className="flex-1">{actions.length} việc cần làm</Title>
            <Button onClick={() => copyText(actions.map((a) => `${a.deadline ? vnDate(a.deadline) : 'Không ghi hạn'}: ${a.text}`).join('\n'), 'Đã chép danh sách')}>Chép danh sách</Button>
            <Button onClick={() => setBoard(false)}>Về tóm tắt</Button>
          </div>
          <div className="mt-5 grid gap-6" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))' }}>
            {days.map((day) => {
              const list = actions.filter((a) => a.deadline === day)
              return (
                <section key={day} className="space-y-3">
                  <div className="flex items-baseline justify-between"><h2 className={cx(day && 'text-primary')}>{day ? vnDate(day) : 'Không ghi hạn'}</h2><Muted>{list.length} việc</Muted></div>
                  {list.map((a) => {
                    const [who, what] = splitActor(a.text)
                    return <Box key={a.key} className="px-[18px] py-4">{who && <p className="mb-1.5 text-sm font-semibold">{who}</p>}<p className="text-sm leading-[22px]">{what}</p></Box>
                  })}
                </section>
              )
            })}
          </div>
        </div>
      </div>
    )
  }

  function pick(key: string) {
    const spot = regions.find((r) => r.key === key)
    if (spot) setPage(spot.page)
    setOpen(open === key ? null : key)
  }
  return (
    <Split view={view} marks={regions} open={open} onPick={pick}>
      <Pane title="Tóm tắt" facts={[`${view.file.pages} trang`, secs(total), checked(trial.marks)]}>
        <p className="border-b border-border px-5 pt-[18px] pb-5 text-base leading-[26px]">{output.summary}</p>
        <Panel title="Ý chính" count={output.keyPoints.length}>
          <ul className="m-0 list-disc space-y-1.5 border-b border-border py-4 pr-5 pl-10 text-[15px] leading-6">{output.keyPoints.map((point, i) => <li key={i}>{point}</li>)}</ul>
        </Panel>
        <Panel title="Việc cần làm" meta={first ? `hạn gần nhất ${vnDate(first)}` : actions.length ? '' : 'văn bản không giao việc nào'} count={actions.length}>
          {actions.map((a) => {
            const m = trial.marks[a.key]
            const quote = a.deadline ? sentenceOf(String(result.data?.text ?? ''), a.deadline) : null
            return (
              <FieldRow key={a.key} label={<span className={cx('measured', a.deadline && 'font-semibold text-primary')}>{a.deadline ? vnDate(a.deadline) : 'không hạn'}</span>} value={<span className="font-normal">{a.text}</span>} verdict={m?.verdict}
                active={active === a.key} open={open === a.key} onHover={(on) => setActive(on ? a.key : null)} onClick={() => pick(a.key)}>
                {quote && <div className="space-y-2"><p className="text-sm font-semibold">Câu nêu hạn trong văn bản</p><Quote>{quote}</Quote></div>}
                {!quote && <p className="text-[13px] text-muted-foreground">Văn bản không ghi hạn cho việc này.</p>}
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="primary" onClick={() => mark(a.key, { verdict: 'ok', value: null })}>Việc này tách đủ</Button>
                  <Button size="sm" onClick={() => mark(a.key, { verdict: 'wrong', value: null })}>Thiếu hay sai</Button>
                  {m && <Button size="sm" variant="ghost" onClick={() => mark(a.key, null)}>Bỏ chấm</Button>}
                </div>
              </FieldRow>
            )
          })}
          {actions.length > 1 && <div className="px-5 py-4"><Button size="sm" onClick={() => setBoard(true)}>Xem theo hạn</Button></div>}
        </Panel>
      </Pane>
    </Split>
  )
}

// ---------- trat-form ----------

const formValue = (value: unknown, field: TemplateField) => (value === null || value === undefined || value === '' ? null : field.type === 'date' ? vnDate(String(value)) : String(value))

function FormResult(view: FileView) {
  const { trial, result, active, setActive, setPage, mark } = view
  const [open, setOpen] = useState<string | null>(null)
  const template = result.template!
  const output = result.output as Record<string, unknown>
  const regions = result.regions ?? []
  function pick(key: string) {
    const spot = regions.find((r) => r.key === key)
    if (spot) setPage(spot.page)
    setOpen(open === key ? null : key)
  }
  const row = (key: string, field: TemplateField, raw: unknown) => {
    const value = formValue(raw, field)
    const m = trial.marks[key]
    return (
      <FieldRow key={key} label={field.name} value={m?.value ?? value} missing="tờ đơn không ghi" verdict={m?.verdict} active={active === key} open={open === key} onHover={(on) => setActive(on ? key : null)} onClick={() => pick(key)}>
        <Verify url={(n) => pageUrl(view.file, n)} spots={regions.filter((r) => r.key === key)} value={value ?? ''} mark={m} onMark={(v) => mark(key, v)}
          placeLabel={value ? 'Giá trị này không nằm nguyên văn trên trang.' : 'Trát không thấy trường này. Tờ đơn có ghi thì gõ vào đây.'} />
      </FieldRow>
    )
  }
  const filled = (item: Record<string, unknown> | null, fields: TemplateField[]) => fields.filter((f) => formValue(item?.[f.key], f)).length
  const listOf = (key: string) => (Array.isArray(output[key]) ? output[key] : []) as Record<string, unknown>[]
  const count = template.groups.reduce((n, g) => n + (g.key ? listOf(g.key).reduce((m, item) => m + filled(item, g.fields), 0) : filled(output, g.fields)), 0)
  const panels = template.groups.map((group) => {
    if (!group.key) {
      return <Panel key={group.title} title={group.title} count={`${group.fields.length} trường`}>{group.fields.map((f) => row(f.key, f, output[f.key]))}</Panel>
    }
    const list = listOf(group.key)
    if (!list.length) return <Panel key={group.key} title={group.title} meta="tờ đơn không có mục nào" count={0} defaultOpen={false} />
    return list.map((item, i) => {
      const texts = group.fields.map((f) => formValue(item?.[f.key], f))
      return (
        <ItemPanel key={`${group.key}-${i}`} title={texts[0] ?? `${group.title} ${i + 1}`} meta={texts.slice(1, 3).filter(Boolean).join(', ')} n={i + 1} start={i === 0} force={!!active?.startsWith(`${group.key}.${i}.`) && open === active}>
          {group.fields.map((f) => row(`${group.key}.${i}.${f.key}`, f, item?.[f.key]))}
        </ItemPanel>
      )
    })
  })
  return (
    <Split view={view} marks={regions} open={open} onPick={pick}>
      <Pane title="Kết quả" facts={[`${count} trường`, secs((trial.ms ?? 0) / 1000), checked(trial.marks)]}>{panels}</Pane>
    </Split>
  )
}

// một người hay một mục của danh sách; bấm vào vùng của nó trên trang thì tự mở
function ItemPanel({ title, meta, n, start, force, children }: { title: string; meta: string; n: number; start: boolean; force: boolean; children: React.ReactNode }) {
  const [open, setOpen] = useState(start)
  if (force && !open) setOpen(true)
  return <Panel title={title} meta={meta} count={n} open={open} onToggle={() => setOpen(!open)}>{children}</Panel>
}
