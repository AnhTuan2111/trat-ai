// Màn kết quả của năm model nhận dữ liệu (Figma: Flow 03, 07, 08, 09, 11). Kết quả của trat-search nằm ở search.tsx.
import { useMemo, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type Mark, type Period, type Suggested, type Trial, type Unit } from '../../api'
import { copyText } from '../../components/Json'
import { Box, CheckBox, Group, ListRow, Muted, Panel, REVIEW, TextArea, Title, type DocFacts } from '../../components/kit'
import { Button, cx, SearchInput } from '../../components/ui'
import { msText, pct, plain, vnDate } from '../../lib'
import type { DataView } from './data'
import { DocColumn } from './forms'
import { Ground } from './parts'
import { CLASSIFY, useWorkspace, waitTrial } from './state'

type Doc = DocFacts & Record<string, string | null | undefined>

// hai nút chấm một kết quả; bấm lại nút đang chọn thì bỏ chấm
function Judge({ mark, onMark, ok, wrong }: { mark?: Mark; onMark: (mark: Mark | null) => void; ok: string; wrong: string }) {
  const button = (verdict: Mark['verdict'], name: string) => {
    const on = mark?.verdict === verdict
    return <Button size="sm" aria-pressed={on} variant={on ? 'primary' : 'outline'} onClick={() => onMark(on ? null : { verdict, value: null })}>{name}</Button>
  }
  return <>{button('ok', ok)}{button('wrong', wrong)}</>
}

// ---------- trat-classify ----------

export function ClassifyResult({ result, trial, mark }: DataView) {
  const [, setParams] = useSearchParams()
  const output = result.output as Record<string, Suggested>
  const abstract = String(result.data?.abstract ?? '')
  if (result.alone) {
    const cell = (v: Suggested, changed: boolean) => (
      <div className="min-w-0">
        <p className="flex items-baseline gap-3"><span className={cx('flex-1 text-lg font-semibold', !v && 'text-muted-foreground')}>{changed ? <mark className="rounded bg-mark px-1.5 text-inherit">{v?.value ?? 'chưa đủ chắc'}</mark> : v?.value ?? 'chưa đủ chắc'}</span>{v && <span className={cx('measured text-[13px]', v.confidence < REVIEW ? 'font-semibold text-primary' : 'text-muted-foreground')}>{pct(v.confidence)}</span>}</p>
        <p className="mt-1 text-[13px] leading-5 text-muted-foreground">{v?.reason}</p>
      </div>
    )
    const [alone, both] = [result.steps.find((s) => s.name.includes('trích yếu')), result.steps.find((s) => s.name.includes('có dự thảo'))]
    return (
      <Ground narrow>
        <div className="flex flex-wrap items-baseline gap-3"><Title className="flex-1">Có dự thảo thì khác gì?</Title>{alone && both && <Muted>{msText(alone.seconds * 1000)} và {msText(both.seconds * 1000)}</Muted>}</div>
        <Box className="px-6 py-4"><p className="text-base font-medium">{abstract}</p></Box>
        <Box>
          <div className="grid grid-cols-[110px_1fr_1fr] gap-x-8 border-b border-border px-6 py-3.5 text-sm font-semibold"><span /><span>Chỉ trích yếu</span><span>Có dự thảo</span></div>
          {CLASSIFY.map(([key, name]) => (
            <div key={key} className="grid grid-cols-[110px_1fr_1fr] gap-x-8 border-b border-border px-6 py-[18px] last:border-b-0"><span className="text-sm leading-7 text-muted-foreground">{name}</span>{cell(result.alone![key], false)}{cell(output[key], result.alone![key]?.value !== output[key]?.value)}</div>
          ))}
        </Box>
      </Ground>
    )
  }
  return (
    <Ground narrow>
      {abstract && <Box className="px-6 py-4"><p className="flex gap-4"><Muted className="shrink-0 leading-6">Trích yếu</Muted><span className="text-base font-medium">{abstract}</span></p></Box>}
      <div className="grid gap-5 md:grid-cols-2">
        {CLASSIFY.map(([key, name]) => {
          const v = output[key]
          return (
            <Box key={key} className="flex flex-col gap-2 px-6 py-[22px]">
              <p className="flex text-[13px]"><span className="flex-1 text-muted-foreground">{name}</span>{v && <span className={cx('measured font-medium', v.confidence < REVIEW && 'text-primary')}>{pct(v.confidence)}</span>}</p>
              <p className={cx('text-[28px] leading-9 font-semibold', !v && 'text-muted-foreground')}>{v?.value ?? 'chưa đủ chắc'}</p>
              <p className="flex-1 text-sm leading-[22px] text-muted-foreground">{v?.reason ?? 'Trát để trống chứ không đoán bừa'}</p>
              {v && <div className="flex gap-2 pt-1"><Judge mark={trial.marks[key]} onMark={(m) => mark(key, m)} ok="Đúng" wrong="Sai" /></div>}
            </Box>
          )
        })}
      </div>
      <div className="flex flex-wrap items-center gap-3"><span className="flex-1 text-sm text-muted-foreground">{result.data?.text ? `Trát đọc dự thảo, mất ${msText(trial.ms)}.` : `Mới có trích yếu, chưa đọc dự thảo. Mất ${msText(trial.ms)}.`}</span>{!result.data?.text && <Button onClick={() => setParams({ edit: '1' }, { replace: true })}>Thêm dự thảo rồi so</Button>}</div>
    </Ground>
  )
}

// ---------- trat-related ----------

type Candidate = { id: string; symbolNumber?: string; abstract: string; org?: string; date?: string; type?: string }
type Hit = { id: string; reason: string; confidence: number }

// chia một câu thành các đoạn trùng và không trùng với câu kia; chỉ tính trùng khi có từ hai chữ liền nhau
function shared(text: string, other: string): { text: string; on: boolean }[] {
  const words = text.split(/\s+/)
  const norm = (w: string) => w.toLowerCase().replace(/[.,;:"“”()]/g, '')
  const mine = words.map(norm)
  const pairs = new Set(other.split(/\s+/).map(norm).flatMap((w, i, all) => (i ? [`${all[i - 1]} ${w}`] : [])))
  const on = mine.map((w, i) => pairs.has(`${mine[i - 1]} ${w}`) || pairs.has(`${w} ${mine[i + 1]}`))
  const out: { text: string; on: boolean }[] = []
  words.forEach((w, i) => { const last = out.at(-1); if (last && last.on === on[i]) last.text += ` ${w}`; else out.push({ text: w, on: on[i] }) })
  return out
}

export function RelatedResult({ result, trial, mark }: DataView) {
  const [open, setOpen] = useState<string | null>(null)
  const { doc, candidates } = result.data as unknown as { doc: Doc; candidates: Candidate[] }
  const hits = (result.output.items as Hit[]).map((hit) => ({ hit, c: candidates.find((c) => c.id === hit.id) })).filter((x): x is { hit: Hit; c: Candidate } => !!x.c)
  const rest = candidates.filter((c) => !hits.some((x) => x.c.id === c.id))
  const sub = (c: Candidate) => [c.org, vnDate(c.date)].filter(Boolean).join(', ')
  const why = (reason: string) => reason.replace(/\s*\(độ liên quan [\d,.]+\)/, '')
  const now = hits.find((x) => x.c.id === open)

  if (now) {
    const same = shared(now.c.abstract, doc.abstract).filter((p) => p.on).reduce((n, p) => n + p.text.split(' ').length, 0) / Math.max(1, now.c.abstract.split(/\s+/).length)
    const side = (label: string, symbol: string, abstract: string, other: string, facts: [string, string | null | undefined][]) => (
      <Box className="px-7 py-6">
        <Muted>{label}</Muted>
        <p className="mt-1 text-[28px] leading-9 font-semibold">{symbol}</p>
        <p className="mt-3 text-xl leading-[34px] font-medium">{shared(abstract, other).map((p, i) => (p.on ? <mark key={i} className="rounded bg-mark box-decoration-clone px-1 py-0.5 text-inherit">{p.text}</mark> : <span key={i}> {p.text} </span>))}</p>
        <dl className="mt-4 mb-0">{facts.filter(([, v]) => v).map(([k, v]) => <div key={k} className="flex border-b border-border py-2.5 text-sm last:border-b-0"><dt className="flex-1 text-muted-foreground">{k}</dt><dd className="m-0 font-medium">{v}</dd></div>)}</dl>
      </Box>
    )
    return (
      <Ground>
        <div className="flex flex-wrap items-center gap-3"><Title className="flex-1">Hai văn bản này liên quan thế nào?</Title><Button onClick={() => setOpen(null)}>Về danh sách</Button></div>
        <div className="grid items-start gap-6 lg:grid-cols-2">
          {side('Đang xem', doc.symbolNumber || 'Chưa có số', doc.abstract, now.c.abstract, [['Loại', doc.docType ?? doc.type], ['Cơ quan', doc.issuingOrg], ['Ngày', vnDate(doc.date ?? doc.documentDate)]])}
          {side('Được chọn', now.c.symbolNumber || now.c.id, now.c.abstract, doc.abstract, [['Loại', now.c.type], ['Cơ quan', now.c.org], ['Ngày', vnDate(now.c.date)]])}
        </div>
        <Box className="flex flex-wrap items-center gap-5 px-7 py-5">
          <span className="text-[32px] leading-10 font-semibold">{pct(now.hit.confidence)}</span>
          <div className="min-w-[220px] flex-1"><p className="text-base font-semibold">{why(now.hit.reason)}</p><p className="text-sm text-muted-foreground">{same > 0.95 ? 'Hai trích yếu trùng nhau toàn bộ.' : same > 0.05 ? `Khoảng ${pct(same)} số chữ của trích yếu được chọn trùng với văn bản đang xem.` : 'Hai trích yếu gần như không dùng chữ chung, Trát xét theo nghĩa.'}</p></div>
          <Judge mark={trial.marks[now.c.id]} onMark={(m) => mark(now.c.id, m)} ok="Có liên quan" wrong="Không liên quan" />
        </Box>
      </Ground>
    )
  }
  return (
    <Ground>
      <div className="flex gap-6 max-lg:flex-col">
        <DocColumn label="Đang xem" doc={doc as never} samples={[]} />
        <div className="min-w-0 flex-1 space-y-4">
          <div className="flex items-baseline gap-3"><h2 className="flex-1 text-xl">{hits.length ? `${hits.length} văn bản liên quan` : 'Không có văn bản nào liên quan'}</h2><Muted>{msText(trial.ms)}</Muted></div>
          {hits.map(({ hit, c }) => (
            <Box key={c.id} className="px-6 py-5">
              <p className="flex flex-wrap items-baseline gap-x-3.5"><span className="measured text-[15px] font-semibold">{c.symbolNumber || c.id}</span><Muted className="flex-1">{sub(c)}</Muted><span className={cx('text-xl font-semibold', hit.confidence < REVIEW && 'text-primary')}>{pct(hit.confidence)}</span></p>
              <p className="mt-2 text-lg leading-7 font-medium">{c.abstract}</p>
              <div className="mt-3 flex items-center gap-3"><span className="flex-1 text-sm text-muted-foreground">{why(hit.reason)}{trial.marks[c.id] && `, bạn chấm ${trial.marks[c.id].verdict === 'ok' ? 'có' : 'không'} liên quan`}</span><Button size="sm" onClick={() => setOpen(c.id)}>Đặt cạnh nhau</Button></div>
            </Box>
          ))}
          {rest.length > 0 && (
            <Box><Panel title="Không chọn" meta="điểm dưới mức nhận" count={rest.length} defaultOpen={!hits.length || rest.length < 12}>
              {rest.map((c) => <div key={c.id} className="flex gap-5 border-b border-border px-5 py-3 last:border-b-0"><span className="measured w-40 shrink-0 truncate text-[13px] text-muted-foreground">{c.symbolNumber || c.id}</span><span className="min-w-0"><span className="block text-sm">{c.abstract}</span><span className="text-xs text-muted-foreground">{sub(c)}</span></span></div>)}
            </Panel></Box>
          )}
        </div>
      </div>
    </Ground>
  )
}

// ---------- trat-route ----------

type Place = { id: string; role: string; reason: string; confidence: number }

export function RouteResult({ result, trial, mark, id }: DataView) {
  const { doc, candidates } = result.data as unknown as { doc: Doc; candidates: Unit[] }
  const items = result.output.items as Place[]
  const [edited, setEdited] = useState<Unit[] | null>(null)
  const [after, setAfter] = useState<Trial | null>(null)
  const { model } = useWorkspace()
  const name = (unit: string) => candidates.find((u) => u.id === unit)?.name ?? unit
  const [first, ...others] = items
  const rest = candidates.filter((u) => !items.some((x) => x.id === u.id))
  const busy = after?.status === 'running'

  async function again() {
    try {
      const made = await api.startTrial({ model, input_id: id, options: { data: { candidates: edited } } })
      setAfter(made)
      setAfter(await waitTrial(made))
    } catch (error) {
      toast.error((error as Error).message)
      setAfter(null)
    }
  }

  if (edited) {
    const bars = (title: string, list: Place[] | null) => (
      <Box className="px-6 py-5">
        <p className="mb-2 text-sm font-semibold">{title}</p>
        {list ? list.map((x, i) => (
          <div key={x.id} className="flex items-center gap-4 py-3">
            <span className="min-w-0 flex-1 truncate text-sm font-medium">{name(x.id)}</span>
            <span className="h-2.5 w-[200px] max-sm:w-24"><span className={cx('block h-full rounded-full', i ? 'bg-input' : 'bg-foreground')} style={{ width: `${Math.max(2, x.confidence * 100)}%` }} /></span>
            <span className="measured w-11 text-right text-sm font-medium">{pct(x.confidence)}</span>
          </div>
        )) : <p className="py-3 text-sm text-muted-foreground">{busy ? 'Trát đang chấm lại' : 'Sửa bên trái rồi bấm Chạy với bản sửa.'}</p>}
      </Box>
    )
    const changed = edited.some((u, i) => u.duties !== candidates[i].duties)
    const shown = [...items.map((x) => x.id), ...edited.filter((u, i) => u.duties !== candidates[i].duties).map((u) => u.id)]
    return (
      <Ground>
        <div className="flex flex-wrap items-center gap-2.5"><Title className="flex-1">Sửa chức năng thì kết quả đổi ra sao?</Title><Button onClick={() => { setEdited(null); setAfter(null) }}>Về kết quả</Button><Button variant="primary" busy={busy} disabled={!changed} onClick={again}>Chạy với bản sửa</Button></div>
        <div className="grid items-start gap-7 lg:grid-cols-[420px_minmax(0,1fr)]">
          <div className="space-y-5">
            {[...new Set(shown)].map((uid) => { const i = edited.findIndex((u) => u.id === uid); return <Group key={uid} label={edited[i].name}><TextArea min={3} value={edited[i].duties} onChange={(event) => setEdited(edited.map((u, k) => (k === i ? { ...u, duties: event.target.value } : u)))} /></Group> })}
            <p className="text-sm leading-[22px] text-muted-foreground">Bản sửa chỉ dùng cho lần chạy này. Muốn sửa hẳn thì bấm Sửa đầu vào.</p>
          </div>
          <div className="space-y-5">{bars('Trước khi sửa', items)}{bars('Sau khi sửa', (after?.result?.output.items as Place[]) ?? null)}{after?.status === 'error' && <p className="text-primary">{after.error}</p>}</div>
        </div>
      </Ground>
    )
  }
  return (
    <Ground>
      <div className="flex gap-6 max-lg:flex-col">
        <DocColumn label="Văn bản đến" doc={doc as never} samples={[]}><Button className="mt-3" onClick={() => setEdited(candidates)}>Sửa chức năng rồi thử lại</Button></DocColumn>
        <div className="min-w-0 flex-1 space-y-4">
          <div className="flex items-baseline gap-3"><h2 className="flex-1 text-xl">Giao cho</h2><Muted>{msText(trial.ms)}</Muted></div>
          {first && (
            <Box className="px-6 py-5">
              <p className="flex text-[13px]"><span className="flex-1 font-medium text-primary">Chủ trì</span><span className="measured font-medium">{pct(first.confidence)}</span></p>
              <p className="mt-1 text-[28px] leading-9 font-semibold">{name(first.id)}</p>
              <p className="mt-2 text-sm leading-[22px] text-muted-foreground">{candidates.find((u) => u.id === first.id)?.duties}</p>
              <div className="mt-3 flex gap-2"><Judge mark={trial.marks[first.id]} onMark={(m) => mark(first.id, m)} ok="Giao đúng nơi" wrong="Sai nơi" /></div>
            </Box>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            {others.map((x, i) => <Box key={x.id} className="px-5 py-4"><p className="flex text-[13px] text-muted-foreground"><span className="flex-1">Có thể phối hợp</span>xếp thứ {i + 2}</p><p className="mt-1.5 text-base font-semibold">{name(x.id)}</p><p className="mt-1.5 text-[13px] leading-5 text-muted-foreground">{candidates.find((u) => u.id === x.id)?.duties}</p></Box>)}
          </div>
          {rest.length > 0 && <Box><Panel title={`${rest.length} nơi còn lại`} meta={rest.map((u) => u.name).join(', ')} defaultOpen={false}>{rest.map((u) => <ListRow key={u.id} name={u.name} sub={u.duties} />)}</Panel></Box>}
        </div>
      </div>
    </Ground>
  )
}

// ---------- trat-retention ----------

export function RetentionResult({ result, trial, mark }: DataView) {
  const { doc, periods } = result.data as unknown as { doc: Doc; periods: Period[] }
  const answer = result.output as { id: string | null; reason: string; confidence: number }
  const [browse, setBrowse] = useState(false)
  const [find, setFind] = useState('')
  const m = trial.marks.id
  const own = m?.verdict === 'wrong' && m.value ? periods.find((p) => p.id === m.value) : undefined
  const model = periods.find((p) => p.id === answer.id)
  const hit = own ?? model
  const [group, setGroup] = useState(hit?.group ?? periods[0]?.group)
  const [pick, setPick] = useState<string | null>(hit?.id ?? null)
  const wanted = plain(find.trim())
  const listed = useMemo(() => (wanted ? periods.filter((p) => plain(`${p.name} ${p.years}`).includes(wanted)) : periods.filter((p) => p.group === group)), [periods, wanted, group])

  if (browse) {
    return (
      <Ground>
        <div className="flex flex-wrap items-center gap-2.5">
          <Title className="flex-1">Chọn mục khác</Title>
          <SearchInput className="w-[320px] max-sm:w-full" autoFocus aria-label="Tìm trong bảng thời hạn" placeholder="Tìm trong bảng thời hạn" value={find} onChange={(event) => setFind(event.target.value)} />
          <Button onClick={() => setBrowse(false)}>Thôi</Button>
          <Button variant="primary" disabled={!pick || pick === hit?.id} onClick={() => { mark('id', pick === answer.id ? { verdict: 'ok', value: null } : { verdict: 'wrong', value: pick }); setBrowse(false) }}>Dùng mục này</Button>
        </div>
        <div className="flex items-start gap-6 max-lg:flex-col">
          {!wanted && <Box className="max-h-[70vh] w-[340px] shrink-0 overflow-y-auto max-lg:w-full">{[...new Set(periods.map((p) => p.group))].map((g) => <ListRow key={g} name={g} current={g === group} onClick={() => setGroup(g)} />)}</Box>}
          <Box className="max-h-[70vh] w-full flex-1 overflow-y-auto">
            {listed.length ? listed.map((p) => <ListRow key={p.id} name={p.name} value={p.years} marked={p.id === answer.id} current={p.id === pick} onClick={() => setPick(p.id)} />) : <p className="px-5 py-8 text-muted-foreground">Không có mục nào khớp.</p>}
          </Box>
        </div>
      </Ground>
    )
  }
  const siblings = hit ? periods.filter((p) => p.group === hit.group) : []
  const at = siblings.findIndex((p) => p.id === hit?.id)
  const near = siblings.slice(Math.max(0, at - 2), at + 5)
  return (
    <Ground>
      <div className="flex gap-6 max-lg:flex-col">
        <DocColumn label="Văn bản" doc={doc as never} samples={[]} />
        <div className="min-w-0 flex-1 space-y-5">
          <Box className="px-[30px] py-[26px]">
            {hit ? (
              <>
                <p className="flex text-sm text-muted-foreground"><span className="flex-1">{own ? 'Bạn chọn' : 'Lưu trong'}</span>{!own && <span className={cx(answer.confidence < REVIEW && 'font-semibold text-primary')}>{pct(answer.confidence)}</span>}<span>{own ? '' : `, ${msText(trial.ms)}`}</span></p>
                <p className="mt-2 text-[44px] leading-[52px] font-semibold tracking-[-0.02em] [overflow-wrap:anywhere] max-sm:text-3xl">{hit.years}</p>
                <p className="mt-2 text-lg leading-7 font-medium">{hit.name}</p>
                <p className="mt-1 text-sm text-muted-foreground">{hit.group}</p>
                {!own && <p className="mt-3 text-sm leading-[22px]">{answer.reason}{answer.confidence <= 0.5 && '. Không mục chuyên môn nào đủ gần nên Trát lấy mục chung, bạn nên xem lại.'}</p>}
                {own && model && <p className="mt-2 text-sm text-muted-foreground">Trát chọn: {model.name} {model.years}</p>}
              </>
            ) : <><p className="text-2xl font-semibold">Không mục nào đủ chắc</p><p className="mt-1.5 text-sm text-muted-foreground">{answer.reason}</p></>}
            <div className="mt-4 flex flex-wrap gap-2">{model && !own && <Button aria-pressed={m?.verdict === 'ok'} variant={m?.verdict === 'ok' ? 'outline' : 'primary'} onClick={() => mark('id', m?.verdict === 'ok' ? null : { verdict: 'ok', value: null })}>{m?.verdict === 'ok' ? 'Đã nhận mục này' : 'Mục này hợp'}</Button>}<Button onClick={() => setBrowse(true)}>Chọn mục khác</Button>{own && <Button onClick={() => mark('id', null)}>Về mục Trát chọn</Button>}</div>
          </Box>
          {hit && <Box><Panel title="Các mục cùng nhóm" count={siblings.length}>{near.map((p) => <ListRow key={p.id} name={p.name} value={p.years} marked={p.id === hit.id} />)}</Panel></Box>}
        </div>
      </div>
    </Ground>
  )
}

// ---------- trat-draft ----------

type DraftData = { docType: string; abstract: string; purpose: string; recipients?: string[]; orgName?: string }

function Sheet({ data, body, className }: { data: DraftData; body: string; className?: string }) {
  const letter = data.docType === 'Công văn'
  const to = data.recipients?.length ? `Kính gửi: ${data.recipients.join('; ')}.` : null
  return (
    <article className={cx('bg-white font-[Tinos,"Times_New_Roman",serif] text-base leading-[26px] shadow-e2', className)}>
      <header className="mx-auto max-w-[36ch] text-center font-bold text-balance">{!letter && <span className="block uppercase">{data.docType}</span>}{data.abstract}</header>
      {to && <p className="mt-4">{to}</p>}
      {body.split(/\n{2,}|\n/).filter((p) => p.trim()).map((p, i) => <p key={i} className="mt-4">{p}</p>)}
    </article>
  )
}

const bare = (text: string) => plain(text).split(/[^a-z0-9]+/).filter((w) => w.length > 1)

export function DraftResult({ result, trial, id }: DataView) {
  const data = result.data as unknown as DraftData
  const output = result.output as unknown as { outline: string[]; body: string }
  const [view, setView] = useState<'draft' | 'trace' | 'blank'>(result.blank ? 'blank' : 'draft')
  const { run } = useWorkspace()
  const paragraphs = output.body.split(/\n{2,}|\n/).filter((p) => p.trim())
  const back = <Button onClick={() => setView('draft')}>Về bản nháp</Button>

  if (view === 'trace') {
    const ideas = data.purpose.split(/[,;:.\n](?:\s|$)/).map((x) => x.trim()).filter((x) => bare(x).length > 1)
    const where = ideas.map((idea) => {
      const want = bare(idea)
      const scores = paragraphs.map((p) => { const have = new Set(bare(p)); return want.filter((w) => have.has(w)).length / want.length })
      const best = scores.indexOf(Math.max(...scores))
      return scores[best] >= 0.6 ? best + 1 : null
    })
    return (
      <Ground>
        <div className="flex flex-wrap items-center gap-3"><Title className="flex-1">{where.every(Boolean) ? 'Đủ ý đã đưa' : `Thiếu ${where.filter((w) => !w).length} trên ${ideas.length} ý`}</Title>{back}</div>
        <div className="grid items-start gap-7 lg:grid-cols-[460px_minmax(0,1fr)]">
          <Group label="Ý đã đưa"><Box>{ideas.map((idea, i) => <div key={i} className="flex items-start gap-3.5 border-b border-border px-4 py-2.5 last:border-b-0"><CheckBox on={!!where[i]} className="mt-0.5" /><span><span className="block text-sm font-medium">{idea}</span><span className={cx('text-xs', where[i] ? 'text-muted-foreground' : 'font-medium text-primary')}>{where[i] ? `Có trong đoạn ${where[i]}` : 'Không thấy trong bản viết'}</span></span></div>)}</Box></Group>
          <Group label="Trát viết"><div className="space-y-3">{paragraphs.map((p, i) => <Box key={i} className="px-[22px] py-[18px]"><p className="mb-2 flex text-[13px]"><span className="flex-1 font-semibold">Đoạn {i + 1}</span><span className="text-muted-foreground">{where.filter((w) => w === i + 1).length || 'không có'} ý</span></p><p className="font-[Tinos,serif] text-base leading-[26px]">{p}</p></Box>)}</div></Group>
        </div>
        <p className="text-sm text-muted-foreground">Trang này so chữ của từng ý với từng đoạn, nên ý được viết bằng lời khác hẳn có thể bị báo thiếu.</p>
      </Ground>
    )
  }
  if (view === 'blank' && result.blank) {
    const time = (name: string) => { const s = result.steps.find((x) => x.name.includes(name)); return s ? msText(s.seconds * 1000) : '' }
    const side = (title: string, time_: string, body: string): ReactNode => <Group label={title} meta={time_}><Sheet data={data} body={body} className="px-9 py-8" /></Group>
    return (
      <Ground>
        <div className="flex flex-wrap items-center gap-3"><Title className="flex-1">Bỏ trống ý cần viết thì sao?</Title>{back}</div>
        <div className="grid items-start gap-8 lg:grid-cols-2">{side('Có ý cần viết', time('Trát chạy'), output.body)}{side('Bỏ trống', time('bỏ trống'), result.blank.body)}</div>
      </Ground>
    )
  }
  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-muted px-8 pt-7 pb-16 max-lg:px-4">
      <div className="mx-auto flex max-w-[1016px] items-start gap-9 max-lg:flex-col">
        <Sheet data={data} body={output.body} className="min-h-[720px] w-full max-w-[700px] px-[60px] py-[52px] max-sm:px-6" />
        <aside className="w-[280px] shrink-0 space-y-3.5 max-lg:w-full">
          <p className="text-sm font-semibold">Dàn ý</p>
          <ol className="m-0 list-none space-y-3 p-0">{output.outline.map((item, i) => <li key={i} className="flex gap-3 text-sm leading-[22px]"><span className="font-semibold text-primary">{i + 1}</span>{item}</li>)}</ol>
          <div className="flex flex-col items-start gap-2 pt-3">
            <Button variant="primary" onClick={() => copyText([data.docType === 'Công văn' ? data.abstract : `${data.docType.toUpperCase()}\n${data.abstract}`, data.recipients?.length ? `Kính gửi: ${data.recipients.join('; ')}.` : '', output.body].filter(Boolean).join('\n\n'), 'Đã chép nội dung')}>Chép nội dung</Button>
            {data.purpose?.trim() && <Button onClick={() => setView('trace')}>Đối chiếu với ý đã đưa</Button>}
            {data.purpose?.trim() && <Button onClick={async () => { if (result.blank) setView('blank'); else { const input = await api.input(id); run(input.name, input.data, { blank: true }) } }}>Thử bỏ trống ý cần viết</Button>}
          </div>
          <p className="text-sm text-muted-foreground">{msText(trial.ms)}</p>
        </aside>
      </div>
    </div>
  )
}
