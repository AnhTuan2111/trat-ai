// Kết quả của trat-sign-layout (Figma: Flow 05). Hai phần, đổi bằng công tắc ở đầu khung: Chỗ đặt (các vùng model tìm được, kéo được để sửa) và
// Ghi số, ngày (điền vào chỗ trống trên trang đầu rồi tải bản đã ghi, fill.tsx).
import { useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { pageUrl, type Box as Area, type FillInfo, type Region } from '../../api'
import { Affix, FieldRow, Panel, Segment } from '../../components/kit'
import { Paper, type PageSize } from '../../components/Paper'
import { Button } from '../../components/ui'
import { cut, dec, secs } from '../../lib'
import { FillBlock, FillBoxes } from './fill'
import { startFill, useFillCheck, type FillState } from './fillState'
import { Pane } from './parts'
import { LAYOUT_LINES, ZONES, type FileView } from './state'

type Zone = { page: number; kind: string; box: Area; confidence: number }
type ZoneRow = Zone & { key: string; start: Area; moved: boolean }

export function SignResult(view: FileView) {
  const { file, trial, result, page, setPage, active, setActive, mark } = view
  const canFill = !!result.fill
  const [tab, setTab] = useState<'zones' | 'fill'>('zones')
  const [open, setOpen] = useState<string | null>(null)
  const [draft, setDraft] = useState<{ key: string; box: Area } | null>(null)
  const [fill, setFillState] = useState<FillState | null>(() => (result.fill ? startFill(result.fill) : null))
  const setFill = (change: Partial<FillState>) => setFillState((old) => (old ? { ...old, ...change } : old))
  useFillCheck(trial.id, tab === 'fill' ? fill : null, setFill)

  const zones: ZoneRow[] = ((result.output.zones ?? []) as Zone[]).map((zone, i) => {
    const key = `zone-${i}`
    const saved = trial.marks[key]?.value
    return { ...zone, key, start: zone.box, box: draft?.key === key ? draft.box : saved ? JSON.parse(saved) as Area : zone.box, moved: !!saved }
  })
  const lines = LAYOUT_LINES.map(([key, name]) => ({ key, name, text: result.line_text?.[String(result.output[key] ?? '')] ?? null }))
  const regions = result.regions ?? []
  const marks: Region[] = [
    ...zones.map((z) => ({ key: z.key, label: ZONES[z.kind] ?? z.kind, page: z.page - 1, box: z.box, score: z.confidence })),
    ...regions.filter((r) => !r.key.startsWith('zone-')),
  ].filter((r) => r.page === page && !(draft && r.key === draft.key))

  function pick(key: string) {
    const spot = zones.find((z) => z.key === key)?.page ?? (regions.find((r) => r.key === key)?.page ?? page) + 1
    setPage(spot - 1)
    const next = open === key ? null : key
    setOpen(next)
    const zone = zones.find((z) => z.key === next)
    setDraft(zone ? { key: zone.key, box: zone.box } : null)
  }

  const groups: [string, string[]][] = [['Chữ ký, con dấu', ['SIGN', 'STAMP', 'INITIAL']], ['Số, ngày', ['NUMBER', 'DATE', 'ATTACH_REF']]]
  const fillPage = tab === 'fill' && page === 0 && fill
  // đang ghi số thì trang vẽ bản chưa ký, như bản hệ thống gửi cho model
  const url = fill?.written && page === 0 && tab === 'fill' ? fill.written.url : pageUrl(file, page, tab === 'fill')
  const written = !!fill?.written

  return (
    <div className="flex min-h-0 flex-1 max-lg:flex-col">
      <Paper url={url} alt={`Trang ${page + 1} của ${file.name}`} page={page} pages={file.pages} onPage={setPage} marks={tab === 'zones' ? marks : []} active={active} onActive={setActive} onPick={pick}
        overlay={(size) => (
          <>
            {tab === 'zones' && draft && zones.some((z) => z.key === draft.key && z.page - 1 === page) && (
              <ZoneDrag label={ZONES[zones.find((z) => z.key === draft.key)!.kind] ?? ''} box={draft.box} size={size} onChange={(box) => setDraft({ key: draft.key, box })} />
            )}
            {fillPage && !written && <FillBoxes state={fill} set={setFill} pageWidth={size.width} imageWidth={size.imageWidth} imageHeight={size.imageHeight} />}
          </>
        )} />
      <Pane title={canFill ? <Segment label="Phần đang xem" value={tab} onChange={(t) => { setTab(t); setOpen(null); setDraft(null); if (t === 'fill') setPage(0) }} items={[{ id: 'zones', name: 'Chỗ đặt' }, { id: 'fill', name: 'Ghi số, ngày' }]} /> : 'Chỗ đặt'}
        facts={tab === 'fill' ? [written ? 'đã ghi' : 'trang 1'] : [`${zones.length} vùng`, secs(result.steps[0]?.seconds ?? 0)]}>
        {tab === 'fill' && fill ? (
          <FillBlock file={file} trialId={trial.id} state={fill} set={setFill}
            onWritten={(next, signed, info: FillInfo) => setFill({ written: { url: next, signed }, info, busy: false })}
            onUndone={() => setFill({ written: null })} />
        ) : (
          <>
            {groups.map(([title, kinds]) => {
              const list = zones.filter((z) => kinds.includes(z.kind)).sort((x, y) => kinds.indexOf(x.kind) - kinds.indexOf(y.kind) || x.page - y.page)
              const pages = [...new Set(list.map((z) => z.page))]
              return (
                <Panel key={title} title={title} meta={list.length ? `trang ${pages.join(', ')}` : 'Trát không thấy trên các trang đã gửi'} count={list.length} defaultOpen={list.length > 0}>
                  {list.map((z) => (
                    <FieldRow key={z.key} label={ZONES[z.kind] ?? z.kind} value={<>Trang {z.page}{z.moved && <span className="font-normal text-muted-foreground">, đã dời</span>}</>} score={z.confidence} active={active === z.key} open={open === z.key}
                      onHover={(on) => setActive(on ? z.key : null)} onClick={() => pick(z.key)}>
                      {draft?.key === z.key && <ZoneNumbers box={draft.box} onChange={(box) => setDraft({ key: z.key, box })} />}
                      <div className="flex flex-wrap gap-2">
                        <Button variant="primary" size="sm" disabled={!draft || String(draft.box) === String(trial.marks[z.key]?.value ? JSON.parse(trial.marks[z.key].value!) : z.start)}
                          onClick={() => mark(z.key, { verdict: 'wrong', value: JSON.stringify(draft!.box) })}>Lưu vị trí</Button>
                        <Button size="sm" disabled={!z.moved && String(draft?.box) === String(z.start)} onClick={() => { setDraft({ key: z.key, box: z.start }); if (z.moved) mark(z.key, null) }}>Về chỗ model đoán</Button>
                      </div>
                    </FieldRow>
                  ))}
                </Panel>
              )
            })}
            {result.source === 'text'
              ? <Panel title="Dòng chữ làm mốc" count={lines.filter((l) => l.text).length} defaultOpen={false} meta="để đặt chữ ký số theo dòng">{lines.map((l) => (
                <FieldRow key={l.key} label={l.name} value={l.text && cut(l.text, 90)} active={active === l.key} onHover={(on) => setActive(on ? l.key : null)} onClick={l.text ? () => pick(l.key) : undefined} />
              ))}</Panel>
              : <p className="px-5 py-4 text-[13px] text-muted-foreground">Bản quét không có lớp chữ nên không có dòng làm mốc.</p>}
          </>
        )}
        {tab === 'fill' && written && <p className="px-5 py-4 text-[13px] text-muted-foreground">Số và ngày nằm ở một bản riêng, tệp gốc giữ nguyên.</p>}
      </Pane>
    </div>
  )
}

const FIELDS: [string, (b: Area) => number, (b: Area, v: number) => Area][] = [
  ['Cách mép trái', (b) => b[0], (b, v) => [v, b[1], v + b[2] - b[0], b[3]]],
  ['Cách mép trên', (b) => b[1], (b, v) => [b[0], v, b[2], v + b[3] - b[1]]],
  ['Rộng', (b) => b[2] - b[0], (b, v) => [b[0], b[1], b[0] + v, b[3]]],
  ['Cao', (b) => b[3] - b[1], (b, v) => [b[0], b[1], b[2], b[1] + v]],
]

function ZoneNumbers({ box, onChange }: { box: Area; onChange: (box: Area) => void }) {
  const [typing, setTyping] = useState<{ i: number; text: string } | null>(null)
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-3">
      {FIELDS.map(([name, get, put], i) => (
        <div key={name}>
          <p className="mb-1 text-[13px] text-muted-foreground">{name}</p>
          <span onBlur={() => setTyping(null)}>
            <Affix label={name} suffix="%" value={typing?.i === i ? typing.text : dec(get(box))} onChange={(text) => {
              setTyping({ i, text })
              const v = Number(text.replace(',', '.'))
              if (text.trim() && Number.isFinite(v) && v >= 0 && v <= 100) onChange(put(box, v).map((n) => Math.round(Math.min(100, n) * 100) / 100) as Area)
            }} />
          </span>
        </div>
      ))}
    </div>
  )
}

// khung đang sửa: kéo cả khung để dời, kéo bốn góc để đổi cỡ
function ZoneDrag({ label, box, size, onChange }: { label: string; box: Area; size: PageSize; onChange: (box: Area) => void }) {
  const drag = useRef<{ corner: string; x: number; y: number; box: Area } | null>(null)
  const height = (size.width * size.imageHeight) / size.imageWidth
  function down(event: ReactPointerEvent, corner: string) {
    event.preventDefault()
    event.stopPropagation()
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { corner, x: event.clientX, y: event.clientY, box }
  }
  function move(event: ReactPointerEvent) {
    const d = drag.current
    if (!d) return
    let dx = ((event.clientX - d.x) / size.width) * 100
    let dy = ((event.clientY - d.y) / height) * 100
    let [a, b, c, e] = d.box
    if (!d.corner) {
      dx = Math.min(Math.max(dx, -a), 100 - c)
      dy = Math.min(Math.max(dy, -b), 100 - e)
      a += dx; c += dx; b += dy; e += dy
    } else {
      if (d.corner.includes('w')) a = Math.max(0, Math.min(a + dx, c - 1))
      if (d.corner.includes('e')) c = Math.min(100, Math.max(c + dx, a + 1))
      if (d.corner.includes('n')) b = Math.max(0, Math.min(b + dy, e - 0.5))
      if (d.corner.includes('s')) e = Math.min(100, Math.max(e + dy, b + 0.5))
    }
    onChange([a, b, c, e].map((n) => Math.round(n * 100) / 100) as Area)
  }
  const up = () => { drag.current = null }
  return (
    <div className="fill-box zone-edit fill-box-active" onPointerDown={(event) => down(event, '')} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      style={{ left: `${box[0]}%`, top: `${box[1]}%`, width: `${box[2] - box[0]}%`, height: `${box[3] - box[1]}%` }}>
      <span className="fill-tag">{label}</span>
      {['nw', 'ne', 'sw', 'se'].map((corner) => <span key={corner} className={`fill-handle fill-handle-${corner}`} onPointerDown={(event) => down(event, corner)} onPointerMove={move} onPointerUp={up} />)}
    </div>
  )
}
