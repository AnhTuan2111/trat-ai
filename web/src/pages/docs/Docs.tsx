// Trang Docs (Figma: Flow 15) cho người nối ứng dụng với Trát. Cột trái là mục lục có ô tìm, giữa là lời giải thích và từng trường, bên phải là request và response
// đổi được sang curl, Python, Spring AI; rê chuột vào một trường thì đoạn JSON của nó sáng lên. Chữ của từng model ở content.ts, code mẫu ở code.ts.
import { ArrowRight, ChevronRight, Copy, Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, type ModelId, type ModelInfo } from '../../api'
import { loaders } from '../../cache'
import { CodeCard, copyText, InnerHead, Json } from '../../components/Json'
import { Box, Modal, Panel, Quote, Segment, Table, Td, Tr } from '../../components/kit'
import { Button, buttonClass, cx, IconButton } from '../../components/ui'
import { useSlidePill } from '../../components/useSlidePill'
import { dump, msText, plain } from '../../lib'
import { GROUPS, modelMeta, modelTitle, MODELS } from '../../models'
import { useLoad } from '../../useLoad'
import { baseUrl, curlOf, LANGS, markdown, pythonOf, springOf, type Lang } from './code'
import { BASES, ERRORS, MODEL_DOCS, type BaseModel, type Param } from './content'

const START: [string, string][] = [['connect', 'Kết nối'], ['choose', 'Chọn model'], ['request', 'Gửi request'], ['errors', 'Lỗi']]
const TITLES: Record<string, string> = { ...Object.fromEntries(START), base: 'Model gốc' }
const LANG_KEY = 'trat.docs.lang'
// lượt gọi đầu tiên ở trang Kết nối: ngắn để đọc được cả lệnh
const FIRST_CALL = { q: 'công văn đến tháng trước', today: '2026-12-24', criteria: [{ key: 'date', type: 'DATE' }] }
const FIRST_ANSWER = { kind: 'incoming', filters: [{ key: 'date_gte', value: '2026-11-01' }, { key: 'date_lte', value: '2026-11-30' }], keywords: 'công văn', fullText: false }
const share = (v: number) => `${(v * 100).toFixed(1).replace('.', ',').replace(',0', '')}%`

export function DocsPage() {
  const { topic = 'connect' } = useParams()
  const navigate = useNavigate()
  const model = modelMeta(topic)?.id
  const [finding, setFinding] = useState(false)
  const [copying, setCopying] = useState(false)
  const [lang, setLang] = useState<Lang>(() => (localStorage.getItem(LANG_KEY) as Lang) || 'json')
  const [hit, setHit] = useState<string | null>(null)
  const models = useLoad<ModelInfo[]>('models', loaders.models)
  const info = models.data?.find((m) => m.id === model)
  const pickLang = (next: Lang) => { setLang(next); localStorage.setItem(LANG_KEY, next) }
  const { box, pill } = useSlidePill<HTMLElement>('[aria-current="page"]', topic, { radius: 6 })

  useEffect(() => {
    // phím / mở ô tìm, như nhiều trang tài liệu khác
    const key = (event: globalThis.KeyboardEvent) => { if (event.key === '/' && !(event.target as HTMLElement).closest('input, textarea, dialog')) { event.preventDefault(); setFinding(true) } }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [])

  const link = (id: string, name: string) => (
    <Link key={id} to={`/docs/${id}`} aria-current={id === topic ? 'page' : undefined}
      className={cx('relative block rounded-md px-2.5 py-1.5 text-sm no-underline transition-colors duration-(--dur-short) focus-visible:outline-2 focus-visible:outline-primary', id === topic ? 'font-medium' : 'hover:text-primary')}>{name}</Link>
  )
  const group = (name: string) => <p className="px-2.5 pt-3 pb-1 text-xs font-medium text-muted-foreground">{name}</p>
  const title = model ? modelTitle(model) : TITLES[topic] ?? 'Không có trang này'

  let article: ReactNode
  let code: ReactNode = null
  if (model) {
    article = <ModelArticle model={model} info={info} onHit={setHit} />
    code = <ModelCode model={model} lang={lang} onLang={pickLang} hit={hit} />
  } else if (topic === 'connect') {
    article = <Connect />
    code = <><CodeCard title="Request" meta="chép vào terminal" copy={curlOf('trat-search', FIRST_CALL)}><Json value={curlOf('trat-search', FIRST_CALL)} className="px-5 py-3.5" /></CodeCard><CodeCard title="Response" meta="choices[0].message.content" copy={dump(FIRST_ANSWER)}><Json value={FIRST_ANSWER} className="px-5 py-3.5" /></CodeCard></>
  } else if (topic === 'choose') article = <Choose />
  else if (topic === 'request') {
    const doc = MODEL_DOCS['trat-search']
    const filled = { model: 'trat-search', messages: [{ role: 'user', content: `<du_lieu>${JSON.stringify({ q: doc.data!.q, today: doc.data!.today })}</du_lieu>` }] }
    const raw = { choices: [{ message: { role: 'assistant', content: JSON.stringify(doc.response) }, finish_reason: 'stop' }] }
    article = <SendRequest />
    code = <>{[['Request', 'POST /v1/chat/completions', filled], ['Response', '200', raw], ['Sau khi parse content', 'JSON.parse, json.loads', doc.response]].map(([name, meta, value]) => <CodeCard key={name as string} title={name as string} meta={meta as string} copy={dump(value)}><Json value={value} className="px-5 py-3.5" /></CodeCard>)}</>
  } else if (topic === 'errors') {
    article = <Errors />
    const errors: [string, string, unknown][] = [
      ['Sai tên model', '400', { error: { message: `không có model trat-abc; các model của Trát: ${MODELS.slice(0, 2).map((m) => m.id).join(', ')}, …`, type: 'invalid_request_error', code: 400 } }],
      ['JSON giữa hai thẻ bị hỏng', '400', { error: { message: "JSON giữa thẻ <du_lieu> bị hỏng ở dòng 1, ký tự 17: Expecting ',' delimiter. Hay gặp nhất là dấu ngoặc kép trong văn bản chưa được escape", type: 'invalid_request_error', code: 400 } }],
      ['Sai key', '401', { error: { message: 'sai API key của Trát, hay key đã thu hồi', type: 'invalid_api_key', code: 401 } }],
      ['Thiếu thẻ <du_lieu>', '200, có warning', { choices: ['…'], warning: 'không thấy thẻ <du_lieu> trong tin nhắn user, nên Trát không có dữ liệu để chạy' }],
    ]
    code = <>{errors.map(([name, meta, value]) => <CodeCard key={name} title={name} meta={meta} copy={dump(value)}><Json value={value} className="px-5 py-3.5" /></CodeCard>)}</>
  } else if (topic === 'base') article = <Bases />
  else article = <><h1 className="text-[28px] leading-9">Không có trang này</h1><p>Chọn một mục ở cột trái.</p></>

  return (
    <div className="flex min-h-0 flex-1 max-lg:flex-col lg:h-[calc(100dvh-var(--topbar))] lg:flex-none">
      <aside className="flex w-[264px] shrink-0 flex-col border-r border-border bg-background max-lg:w-full max-lg:border-r-0 max-lg:border-b">
        <div className="p-3 pb-0.5"><button type="button" onClick={() => setFinding(true)} className="input flex h-[34px] items-center gap-2 px-2.5 text-left text-[13px] text-muted-foreground"><Search className="size-4" aria-hidden /><span className="flex-1">Tìm trong Docs</span><kbd className="measured rounded border border-input px-1.5 text-xs">/</kbd></button></div>
        <nav ref={box} aria-label="Mục lục" className="relative min-h-0 flex-1 overflow-y-auto px-3 pb-3 max-lg:max-h-56">
          <span {...pill} className="slide-pill side-glow" />
          {group('Bắt đầu')}{START.map(([id, name]) => link(id, name))}
          {GROUPS.map((g) => <div key={g.name}>{group(g.name)}{g.models.map((m) => link(m.id, m.title))}</div>)}
          {group('Khác')}{link('base', 'Model gốc')}
        </nav>
      </aside>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-background">
        <header className="flex min-h-[60px] shrink-0 flex-wrap items-center gap-2.5 border-b border-border px-5 py-2">
          <p className="text-[15px] font-semibold">{title}</p>
          {model && <span className="measured text-[13px] text-muted-foreground">{model}{info?.active ? `, ${info.active}` : ''}</span>}
          <span className="flex-1" />
          <Button size="sm" onClick={() => setCopying(true)}>Chép cho AI</Button>
          {model && <Link to={`/try/${model}`} className={buttonClass('primary', 'sm')}>Mở Chạy thử</Link>}
        </header>
        {/* màn rộng thì hai cột cuộn riêng: rê vào một trường, cột code tự cuộn tới đoạn JSON mà cột chữ đứng yên dưới con trỏ */}
        <div key={topic} className={cx('min-h-0 flex-1 overflow-y-auto', code && 'xl:grid xl:grid-cols-[minmax(0,1fr)_min(540px,44%)] xl:grid-rows-[minmax(0,1fr)] xl:overflow-hidden')}>
          <div className={cx('min-w-0', code && 'xl:overflow-y-auto')}><article className={cx('mx-auto w-full space-y-8 px-9 py-8 text-[15px] leading-6 max-lg:px-5', code ? 'max-w-[720px]' : 'max-w-[1060px]')}>{article}</article></div>
          {code && <div className="min-w-0 bg-muted xl:overflow-y-auto"><div className="space-y-4 p-6 max-lg:p-4">{code}</div></div>}
        </div>
      </div>
      {finding && <Find onClose={() => setFinding(false)} onGo={(id, field) => { setFinding(false); navigate(`/docs/${id}`); if (field) { setHit(field); requestAnimationFrame(() => document.getElementById(`field-${field}`)?.scrollIntoView({ block: 'center' })) } }} />}
      {copying && <CopyForAi model={model ?? null} onClose={() => setCopying(false)} />}
    </div>
  )
}

// ---------- mảnh dùng chung ----------

function Lead({ title, children }: { title: string; children?: ReactNode }) {
  return <header className="space-y-2"><h1 className="text-[28px] leading-9">{title}</h1>{children && <p className="text-[17px] leading-7">{children}</p>}</header>
}
const Part = ({ title, children }: { title: string; children: ReactNode }) => <section className="space-y-3"><h2>{title}</h2>{children}</section>
const Ink = ({ children }: { children: ReactNode }) => <code className="measured ink-glow rounded px-1 py-px text-[0.9em]">{children}</code>
const Steps = ({ items }: { items: string[] }) => <ol className="m-0 list-none space-y-3 p-0">{items.map((text, i) => <li key={i} className="flex gap-3"><span className="step-ring grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold">{i + 1}</span><span>{text}</span></li>)}</ol>

// khoá JSON ứng với một dòng trong bảng trường: "actions[].deadline" thì tìm "deadline", "numberLine, dateLine" thì tìm khoá đầu
const jsonKey = (name: string) => name.split(',')[0].replace(/\[\]/g, '').split('.').at(-1)!.trim()

function Params({ rows, onHit }: { rows: Param[]; onHit?: (key: string | null) => void }) {
  return (
    <div className="overflow-clip rounded-xl border border-border">
      {rows.map(([name, type, need, text]) => (
        <div key={name} id={`field-${jsonKey(name)}`} onPointerEnter={() => onHit?.(jsonKey(name))} onPointerLeave={() => onHit?.(null)} className={cx('border-b border-border px-4 py-2.5 last:border-b-0', onHit && 'hover:bg-card')}>
          <p className="flex items-baseline gap-2.5"><span className="measured text-[13px] font-semibold">{name}</span><span className="text-[13px] text-muted-foreground">{type}</span><span className="flex-1" />{need && <span className="text-xs font-semibold text-primary">{need}</span>}</p>
          <p className="mt-0.5 text-sm leading-[22px]">{text}</p>
        </div>
      ))}
    </div>
  )
}

function BaseLine({ base, wide }: { base: BaseModel; wide?: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 border-b border-border px-[18px] py-3.5 last:border-b-0">
      <div className={cx('min-w-[220px]', wide ? 'w-[340px]' : 'flex-1')}><p className="text-[15px] font-semibold">{base.name}</p><p className="text-[13px] leading-5 text-muted-foreground">{base.by}, giấy phép {base.license}</p></div>
      {wide && <div className="min-w-[220px] flex-1"><p className="text-sm">{base.use}</p><p className="measured text-[13px] leading-5 text-muted-foreground">{base.models.join(', ')}</p></div>}
      <a href={base.url} target="_blank" rel="noreferrer" className={buttonClass('outline', 'sm')}>Trang gốc</a>
    </div>
  )
}

// ---------- trang của một model ----------

// thời gian lấy từ lượt gọi thật 30 ngày gần đây, điểm lấy từ bản đang chạy: phát hành bản mới thì trang này tự đổi theo
const useSpeeds = () => useLoad('stats:30d::', () => api.stats('30d')).data?.models

function ModelArticle({ model, info, onHit }: { model: ModelId; info?: ModelInfo; onHit: (key: string | null) => void }) {
  const doc = MODEL_DOCS[model]
  const speed = useSpeeds()?.[model]?.mean_ms
  const score = info?.versions.find((v) => v.version === info.active)?.scores?.[0]
  const bases = BASES.filter((b) => b.models.includes(model))
  const facts: [string, ReactNode][] = [['Nhận vào', doc.takes], ['Trung bình mỗi lượt', speed ? msText(speed) : 'chưa có lượt gọi'], ['Đo được', score ? <Link to={`/models/${model}?tab=versions`} title={score.detail}>{score.name}: {share(score.value)}</Link> : 'xem trang Model']]
  return (
    <>
      <Lead title={modelTitle(model)}>{doc.lead}</Lead>
      <dl className="grid grid-cols-3 gap-6 border-y border-border py-3.5 max-sm:grid-cols-1 max-sm:gap-3">{facts.map(([k, v]) => <div key={k}><dt className="text-xs text-muted-foreground">{k}</dt><dd className="m-0 mt-0.5 leading-[22px] font-semibold">{v}</dd></div>)}</dl>
      {doc.flow && <Part title="Một lượt hỏi có tra dữ liệu"><Steps items={doc.flow} /></Part>}
      <Part title="Gửi gì"><Params rows={doc.send} /></Part>
      <Part title="Nhận gì">{doc.getLead && <p>{doc.getLead}</p>}<Params rows={doc.get} onHit={onHit} /></Part>
      <Part title="Chỗ hay vướng">{doc.notes.map((note) => <Quote key={note}>{note}</Quote>)}</Part>
      <div className="space-y-3">
        {info && <Box className="shadow-none outline-1 outline-border"><Panel title="Bên trong chạy thế nào" count={`${info.pipeline.length} bước`} defaultOpen={false}><div className="px-5 py-4 text-sm leading-[22px]"><Steps items={info.pipeline} /></div></Panel></Box>}
        {bases.length > 0 && <Box className="shadow-none outline-1 outline-border"><Panel title="Model gốc" count={bases.length} defaultOpen={false}>{bases.map((b) => <BaseLine key={b.name} base={b} />)}</Panel></Box>}
      </div>
    </>
  )
}

function ModelCode({ model, lang, onLang, hit }: { model: ModelId; lang: Lang; onLang: (lang: Lang) => void; hit: string | null }) {
  const doc = MODEL_DOCS[model]
  const switcher = <Segment label="Ngôn ngữ" className="bg-background" value={lang} onChange={onLang} items={LANGS} />
  const response = doc.response && <CodeCard title="Response" meta="choices[0].message.content" copy={dump(doc.response)}><Json value={doc.response} hit={hit} className="px-5 py-3.5" /></CodeCard>
  if (lang !== 'json') {
    const text = { curl: curlOf, python: pythonOf, spring: springOf }[lang](model)
    return <>{switcher}<CodeCard title="Request" meta={{ curl: 'đặt key vào biến KEY trước', python: 'thư viện openai', spring: 'Spring AI, starter openai' }[lang]} copy={text}><Json value={text} className="px-5 py-3.5" /></CodeCard>{response}</>
  }
  if (doc.turns) return <>{switcher}{doc.turns.map(([title, note, value]) => <CodeCard key={title} title={title} meta={note} copy={dump(value)}><Json value={value} hit={hit} className="px-5 py-3.5" /></CodeCard>)}</>
  const data = doc.data && Object.keys(doc.data).length > 0 ? doc.data : null
  return (
    <>
      {switcher}
      <CodeCard title="Request" meta="POST /v1/chat/completions" copy={dump(doc.request)}>
        <Json value={doc.request} className="px-5 py-3.5" />
        {data && <><InnerHead>Giữa hai thẻ &lt;du_lieu&gt;</InnerHead><Json value={data} className="px-5 py-3.5" /></>}
      </CodeCard>
      {response}
    </>
  )
}

// ---------- các trang bắt đầu ----------

function Connect() {
  const step = (n: number, title: string, text: string, control: ReactNode) => (
    <section className="flex gap-4"><span className="step-ring grid size-[30px] shrink-0 place-items-center rounded-full text-sm font-semibold">{n}</span><div className="min-w-0 flex-1 space-y-2.5"><h2>{title}</h2><p>{text}</p>{control}</div></section>
  )
  return (
    <>
      <Lead title="Kết nối ứng dụng với Trát">Trát nhận request theo chuẩn API của OpenAI, nên ứng dụng nào gọi được OpenAI thì gọi được Trát.</Lead>
      {step(1, 'Tạo key', 'Mỗi ứng dụng một key riêng, để theo dõi lượt gọi và thu hồi mà không ảnh hưởng ứng dụng khác.', <Link to="/keys" className={buttonClass('primary', 'sm')}>Mở trang API key</Link>)}
      {step(2, 'Đặt base URL', 'Ứng dụng đang gọi OpenAI thì chỉ cần đổi địa chỉ này, key và tên model.', <div className="flex items-center gap-2 rounded-lg border border-input py-1 pr-1.5 pl-3.5"><span className="measured min-w-0 flex-1 text-sm font-medium [overflow-wrap:anywhere]">{baseUrl()}</span><IconButton label="Chép địa chỉ" onClick={() => copyText(baseUrl())}><Copy className="size-4" aria-hidden /></IconButton></div>)}
      {step(3, 'Gọi thử', 'Lệnh ở khung Request gọi model hiểu câu hỏi tra cứu, vì model này trả lời ngay. Đặt key vừa tạo vào biến KEY rồi chạy.', <Link to="/docs/request" className={buttonClass('outline', 'sm')}>Xem cách gửi request</Link>)}
      <Part title="Văn bản gửi lên đi đâu?"><p>Mọi model chạy trên máy chủ của Trát, không gọi ra ngoài. Trát ghi lại lúc gọi, key, model, địa chỉ gọi, thời gian chạy và kết quả thành công hay lỗi, không ghi nội dung văn bản. Người quản trị bật lưu nội dung cho key nào thì request và response của key ấy được giữ 7 ngày rồi xoá.</p></Part>
    </>
  )
}

function Choose() {
  const speeds = useSpeeds()
  const navigate = useNavigate()
  const node = (title: string, sub: string, mono?: boolean) => <div className="rounded-[10px] bg-background px-4 py-3 shadow-e1"><p className={cx('text-sm font-semibold whitespace-nowrap', mono && 'measured')}>{title}</p><p className="text-[13px] whitespace-nowrap text-muted-foreground">{sub}</p></div>
  const next = <ArrowRight className="size-4 shrink-0" aria-hidden />
  return (
    <>
      <Lead title="Cần việc gì thì gọi model nào?" />
      <div className="overflow-clip rounded-xl border border-border">
        <Table min={860} columns={[{ name: 'Cần làm gì', width: 210 }, { name: 'Model', width: 150 }, { name: 'Gửi' }, { name: 'Nhận' }, { name: 'Trung bình mỗi lượt', width: 150 }]}>
          {MODELS.map((m) => <Tr key={m.id} onClick={() => navigate(`/docs/${m.id}`)}><Td kind="strong">{m.title}</Td><Td kind="mono">{m.id}</Td><Td>{MODEL_DOCS[m.id].takes}</Td><Td>{MODEL_DOCS[m.id].gives}</Td><Td kind="muted">{speeds?.[m.id]?.mean_ms ? msText(speeds[m.id]!.mean_ms) : 'chưa có lượt gọi'}</Td></Tr>)}
        </Table>
      </div>
      <Part title="Văn bản quét thì gọi hai lượt">
        <p>Chỉ trat-ocr và trat-sign-layout nhận ảnh. Các model khác đọc chữ, nên bản quét phải qua trat-ocr trước. PDF có sẵn lớp chữ thì bỏ được lượt đầu.</p>
        <div className="flex items-center gap-3 overflow-x-auto rounded-xl bg-muted px-6 py-5">{node('Ảnh trang quét', 'PNG, JPEG')}{next}{node('trat-ocr', 'đọc chữ', true)}{next}{node('Chữ của văn bản', 'pages[].text')}{next}{node('trat-extract', 'hay model khác', true)}{next}{node('Số, ngày, người ký', 'JSON')}</div>
      </Part>
    </>
  )
}

function SendRequest() {
  return (
    <>
      <Lead title="Gửi request">Mọi model gọi ở cùng một địa chỉ, khác nhau ở tên model và dữ liệu gửi kèm.</Lead>
      <Part title="Mười model nhận dữ liệu"><p>Dữ liệu là một JSON đặt giữa hai thẻ <Ink>{'<du_lieu>'}</Ink> và <Ink>{'</du_lieu>'}</Ink> trong tin nhắn user. Model cần ảnh thì ảnh nằm cùng tin nhắn ấy. Trát đọc tin nhắn user cuối cùng, bỏ qua tin nhắn system.</p></Part>
      <Part title="Hai model nhận cuộc trò chuyện"><p><Link to="/docs/trat-form">trat-form</Link> và <Link to="/docs/trat-chat">trat-chat</Link> gọi như một model trò chuyện thường, có thêm response_format hay tools.</p></Part>
      <Part title="Đọc kết quả"><Params rows={[['choices[0].message.content', 'chữ', '', 'Kết quả. Đây là chuỗi chứa JSON, nên phải parse thêm một lần.'], ['choices[0].finish_reason', 'chữ', '', 'stop là xong. Riêng trat-chat có thêm tool_calls.'], ['usage', 'object', '', 'Số token. Mười model nhận dữ liệu luôn trả 0.'], ['warning', 'chữ', '', 'Chỉ có khi request thiếu thẻ <du_lieu>: request vẫn thành công nhưng kết quả trống.']]} /></Part>
      <Part title="Đặt thời gian chờ"><p>Đặt theo từng model, vì trat-search trả lời ngay còn trat-summary viết cả đoạn văn nên lâu hơn nhiều. Thời gian trung bình của từng model nằm ở <Link to="/docs/choose">Chọn model</Link>. Ngắt giữa chừng thì phải gọi lại từ đầu.</p></Part>
    </>
  )
}

function Errors() {
  return (
    <>
      <Lead title="Khi request không như ý" />
      <Part title="Mã lỗi">
        <div className="overflow-clip rounded-xl border border-border">{ERRORS.map(([code, title, text]) => <div key={code} className="flex gap-3 border-b border-border px-4 py-3 last:border-b-0"><span className="measured w-16 shrink-0 text-lg font-semibold text-primary">{code}</span><span><span className="block font-semibold">{title}</span><span className="block text-sm leading-[22px] text-muted-foreground">{text}</span></span></div>)}</div>
      </Part>
      <Part title="Trả 200 nhưng trường nào cũng null">
        <p>Trường hợp này không có mã lỗi nên dễ bỏ sót. Xem lần lượt ba chỗ sau:</p>
        <Steps items={['Response có trường warning thì request thiếu thẻ <du_lieu> hay gõ sai tên thẻ.', 'Tên trường gửi lên không khớp với trang của model, như content thay cho text.', 'Chữ gửi lên không giống văn bản hành chính: không có quốc hiệu, dòng Số hay tên loại.']} />
      </Part>
    </>
  )
}

function Bases() {
  return (
    <>
      <Lead title="Trát dựng trên những model nào?">Trát không đưa ra tệp model đã train. Nút Trang gốc mở nơi phát hành chính thức, giấy phép của model nào áp cho model đó. trat-search dùng luật nên không có model gốc.</Lead>
      <div className="overflow-clip rounded-xl border border-border">{BASES.map((b) => <BaseLine key={b.name} base={b} wide />)}</div>
    </>
  )
}

// ---------- tìm trong Docs ----------

type Entry = { page: string; title: string; name: string; text: string; field?: string }
const INDEX: Entry[] = [
  ...MODELS.flatMap((m): Entry[] => {
    const doc = MODEL_DOCS[m.id]
    const base = { page: m.id, title: m.title }
    return [{ ...base, name: m.id, text: doc.lead }, ...[...doc.send, ...doc.get].map(([name, , , text]) => ({ ...base, name, text, field: jsonKey(name) })), ...doc.notes.map((text) => ({ ...base, name: 'Chỗ hay vướng', text }))]
  }),
  ...ERRORS.map(([name, title, text]) => ({ page: 'errors', title: 'Lỗi', name, text: `${title}. ${text}` })),
  ...BASES.map((b) => ({ page: 'base', title: 'Model gốc', name: b.name, text: `${b.by}, ${b.use}` })),
  { page: 'connect', title: 'Kết nối', name: 'base URL, key', text: 'Tạo key, đặt base URL, gọi thử. Văn bản gửi lên đi đâu.' },
  { page: 'choose', title: 'Chọn model', name: 'văn bản quét', text: 'Cần việc gì thì gọi model nào. Văn bản quét thì gọi hai lượt.' },
  { page: 'request', title: 'Gửi request', name: 'thời gian chờ, timeout', text: 'Thẻ <du_lieu>, đọc kết quả, đặt thời gian chờ.' },
]

function Find({ onClose, onGo }: { onClose: () => void; onGo: (page: string, field?: string) => void }) {
  const [text, setText] = useState('')
  const [at, setAt] = useState(0)
  const words = plain(text).split(/\s+/).filter(Boolean)
  const found = useMemo(() => (words.length ? INDEX.filter((e) => { const all = plain(`${e.title} ${e.name} ${e.text}`); return words.every((w) => all.includes(w)) }).slice(0, 30) : []), [words.join(' ')]) // eslint-disable-line react-hooks/exhaustive-deps
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => { list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }) }, [at])
  function key(event: KeyboardEvent) {
    if (event.key === 'ArrowDown') { event.preventDefault(); setAt(Math.min(found.length - 1, at + 1)) }
    if (event.key === 'ArrowUp') { event.preventDefault(); setAt(Math.max(0, at - 1)) }
    if (event.key === 'Enter' && found[at]) onGo(found[at].page, found[at].field)
    if (event.key === 'Escape') onClose()
  }
  return (
    <div className="fixed inset-0 z-(--z-toast)" onPointerDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <div role="dialog" aria-label="Tìm trong Docs" className="tip-in absolute top-[60px] left-3 w-[min(640px,calc(100vw-24px))] overflow-clip rounded-2xl bg-background shadow-e3">
        <label className="flex items-center gap-2.5 border-b border-border px-4 py-3.5"><Search className="size-4 shrink-0" aria-hidden />
          <input autoFocus role="combobox" aria-expanded={found.length > 0} aria-controls="docs-found" aria-label="Tìm trong Docs" placeholder="Tên trường, mã lỗi, việc cần làm" value={text} onKeyDown={key} onChange={(event) => { setText(event.target.value); setAt(0) }} className="min-w-0 flex-1 bg-transparent text-base font-medium outline-none placeholder:font-normal placeholder:text-muted-foreground" />
          {words.length > 0 && <span className="text-[13px] text-muted-foreground">{found.length} kết quả</span>}
        </label>
        {found.length > 0 && (
          <div ref={list} id="docs-found" role="listbox" aria-label="Kết quả" className="max-h-[60vh] overflow-y-auto px-2 pb-2.5">
            {found.map((e, i) => (
              <div key={i}>
                {found[i - 1]?.title !== e.title && <p className="px-3.5 pt-3 pb-1 text-xs font-medium text-muted-foreground">{e.title}</p>}
                <button type="button" role="option" aria-selected={i === at} onPointerMove={() => setAt(i)} onClick={() => onGo(e.page, e.field)} className={cx('flex w-full items-baseline gap-3 rounded-lg px-3.5 py-2 text-left', i === at && 'bg-muted')}>
                  <span className="measured w-[190px] shrink-0 truncate text-[13px] font-semibold max-sm:w-28">{e.name}</span><span className="min-w-0 flex-1 truncate text-sm">{e.text}</span>{i === at && <ChevronRight className="size-4 shrink-0 self-center" aria-hidden />}
                </button>
              </div>
            ))}
          </div>
        )}
        {words.length > 0 && !found.length && <p className="px-5 py-6 text-muted-foreground">Không thấy gì khớp với “{text}”.</p>}
      </div>
    </div>
  )
}

// ---------- chép cho AI ----------

function CopyForAi({ model, onClose }: { model: ModelId | null; onClose: () => void }) {
  const [scope, setScope] = useState<'one' | 'all'>(model ? 'one' : 'all')
  const text = useMemo(() => markdown(scope === 'one' ? model : null), [scope, model])
  function download() {
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([text], { type: 'text/markdown' }))
    link.download = scope === 'one' ? `${model}.md` : 'trat-api.md'
    link.click()
    URL.revokeObjectURL(link.href)
  }
  return (
    <Modal title="Chép cho AI" width={680} onClose={onClose} footer={<><Button onClick={onClose}>Đóng</Button><Button onClick={download}>Tải tệp .md</Button><Button variant="primary" onClick={() => copyText(text)}>Chép</Button></>}>
      <p className="text-sm leading-[22px]">Dán đoạn này cho Claude hay trợ lý viết code khác, kèm lời nhờ nối ứng dụng với Trát. Trong đó không có key.</p>
      {model && <Segment label="Phạm vi" value={scope} onChange={setScope} items={[{ id: 'one', name: 'Model này' }, { id: 'all', name: 'Cả 12 model' }]} />}
      <pre className="measured m-0 h-[46vh] overflow-auto rounded-lg bg-card px-4 py-3.5 text-[13px] leading-[21px] whitespace-pre-wrap [overflow-wrap:anywhere]">{text}</pre>
    </Modal>
  )
}
