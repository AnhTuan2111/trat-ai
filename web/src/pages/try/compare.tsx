// So hai lần chạy của cùng một đầu vào (Figma: Compare two runs). trat-ocr so từng dòng, kèm mảnh trang để biết bên nào khớp; model khác so từng trường của kết quả.
import { useEffect, useState, type ReactNode } from 'react'
import { api, pageUrl, type FileItem, type ModelId, type Trial, type TrialHead } from '../../api'
import { keep, peek } from '../../cache'
import { Box, Select, Title } from '../../components/kit'
import { Crop } from '../../components/Paper'
import { Button, cx, Spinner } from '../../components/ui'
import { cut } from '../../lib'
import { Ground, runName } from './parts'
import type { Region } from '../../api'

type Diff = { key: string; name: string; a: string; b: string; spot?: Region }

function useFull(id: string) {
  const [trial, setTrial] = useState<Trial | null>(peek<Trial>(`trial:${id}`) ?? null)
  if (trial && trial.id !== id) setTrial(peek<Trial>(`trial:${id}`) ?? null)
  useEffect(() => { if (!peek(`trial:${id}`)) api.trial(id).then((t) => setTrial(keep(`trial:${id}`, t))) }, [id])
  return trial?.id === id ? trial : null
}

// hai khung cùng một dòng khi tâm khung này nằm trong khung kia theo chiều dọc và chồng nhau theo chiều ngang
const sameLine = (p: Region['box'], q: Region['box']) => {
  const mid = (p[1] + p[3]) / 2
  return mid > q[1] && mid < q[3] && Math.min(p[2], q[2]) - Math.max(p[0], q[0]) > 0.3 * Math.min(p[2] - p[0], q[2] - q[0])
}

function ocrDiffs(a: Trial, b: Trial): Diff[] {
  const out: Diff[] = []
  for (const page of b.result?.pages ?? []) {
    const old = a.result?.pages?.find((p) => p.page === page.page)
    if (!old) continue
    const left = [...old.lines]
    page.lines.forEach((line, i) => {
      const at = left.findIndex((l) => sameLine(l.box, line.box))
      const other = at < 0 ? null : left.splice(at, 1)[0]
      if (other?.text !== line.text) out.push({ key: `diff-${page.page}-${i}`, name: `Trang ${page.page + 1}, dòng ${i + 1}`, a: other?.text ?? '', b: line.text, spot: { key: '', label: '', page: page.page, box: line.box, score: null } })
    })
    left.forEach((line, i) => out.push({ key: `lost-${page.page}-${i}`, name: `Trang ${page.page + 1}`, a: line.text, b: '', spot: { key: '', label: '', page: page.page, box: line.box, score: null } }))
  }
  return out
}

function flat(value: unknown, path = ''): Record<string, string> {
  if (value === null || typeof value !== 'object') return { [path]: value === null || value === undefined ? '' : String(value) }
  const object = value as Record<string, unknown>
  if ('value' in object && 'confidence' in object) return { [path]: String(object.value ?? '') }
  return Object.assign({}, ...Object.entries(object).filter(([key]) => key !== 'confidence' && key !== 'reason').map(([key, v]) => flat(v, path ? `${path}.${key}` : key)))
}

function fieldDiffs(a: Trial, b: Trial): Diff[] {
  const x = flat(a.result?.output)
  const y = flat(b.result?.output)
  return [...new Set([...Object.keys(x), ...Object.keys(y)])].filter((key) => (x[key] ?? '') !== (y[key] ?? ''))
    .map((key) => ({ key: `diff-${key}`, name: key, a: x[key] ?? '', b: y[key] ?? '', spot: b.result?.regions?.find((r) => r.key === key) }))
}

// phần chữ khác nhau giữa hai câu: bỏ các từ giống ở đầu và ở cuối
function Words({ text, other }: { text: string; other: string }) {
  if (!text) return <span className="text-muted-foreground">không có</span>
  const p = text.split(' '), q = other.split(' ')
  let i = 0
  while (i < p.length && i < q.length && p[i] === q[i]) i++
  let j = 0
  while (j < p.length - i && j < q.length - i && p[p.length - 1 - j] === q[q.length - 1 - j]) j++
  const mid = p.slice(i, p.length - j).join(' ')
  return <>{p.slice(0, i).join(' ')} {mid && <mark className="rounded bg-mark px-1 font-semibold text-inherit">{mid}</mark>} {p.slice(p.length - j).join(' ')}</>
}

export function Compare({ model, file, runs, a, b, bar, title, onPick, onBack }: {
  model: ModelId; file: FileItem | null; runs: TrialHead[]; a: string; b: string; bar: (title: string, info: string, ...right: ReactNode[]) => ReactNode; title: string
  onPick: (a: string, b: string) => void; onBack: () => void
}) {
  const left = useFull(a)
  const right = useFull(b)
  const [marks, setMarks] = useState<Record<string, string>>({})
  const done = runs.filter((r) => r.status === 'ok' || (r.status === 'stopped' && model === 'trat-ocr'))
  const head = (id: string) => runs.find((r) => r.id === id)
  const label = (id: string, side: string) => { const v = head(id)?.version; return v && head(a)?.version !== head(b)?.version ? v : side }
  const names = [label(a, 'lần trước'), label(b, 'lần này')]
  const options = done.map((r) => ({ id: r.id, name: runName(r) }))
  const diffs = left && right ? (model === 'trat-ocr' ? ocrDiffs(left, right) : fieldDiffs(left, right)) : null
  const saved = (key: string) => marks[key] ?? right?.marks[`${key}@${a}`]?.value ?? null
  const count = (what: string) => diffs?.filter((d) => saved(d.key) === what).length ?? 0
  const judged = count('a') + count('b') + count('none')

  function judge(key: string, what: string) {
    setMarks({ ...marks, [key]: what })
    api.mark(b, `${key}@${a}`, { verdict: what === 'none' ? 'wrong' : 'ok', value: what }).then((all) => { if (right) keep(`trial:${b}`, { ...right, marks: all }) })
  }
  return (
    <>
      {bar(title, '', <Button size="sm" onClick={onBack}>Về kết quả</Button>)}
      <Ground narrow>
        <div className="flex flex-wrap items-center gap-3">
          <Title className="flex-1">So hai lần chạy</Title>
          <Select label="Lần thứ nhất" value={a} options={options.filter((o) => o.id !== b)} onChange={(id) => onPick(id, b)} />
          <span className="text-sm text-muted-foreground">với</span>
          <Select label="Lần thứ hai" value={b} options={options.filter((o) => o.id !== a)} onChange={(id) => onPick(a, id)} />
        </div>
        {!diffs ? <Spinner className="mx-auto size-6" /> : !diffs.length ? <Box className="px-6 py-10 text-center"><p className="text-lg font-semibold">Hai lần chạy ra kết quả giống hệt nhau</p></Box> : (
          <>
            <p className="text-[15px] text-muted-foreground">
              {diffs.length} chỗ hai lần {model === 'trat-ocr' ? 'đọc' : 'ra'} khác nhau.{judged > 0 && ` Đã chấm ${judged}: ${names[1]} hơn ${count('b')}, ${names[0]} hơn ${count('a')}.`}
            </p>
            {diffs.slice(0, 200).map((d) => (
              <Box key={d.key} className="space-y-3.5 px-5 py-4">
                <p className="text-[13px] text-muted-foreground">{d.name}</p>
                {file && d.spot && <Crop url={pageUrl(file, d.spot.page)} box={d.spot.box} />}
                <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
                  <dl className="m-0 min-w-[280px] flex-1 space-y-2 text-[15px]">
                    {([[names[0], d.a, d.b], [names[1], d.b, d.a]] as const).map(([name, text, other], i) => (
                      <div key={i} className="flex gap-4"><dt className="measured w-16 shrink-0 text-[13px] leading-6 text-muted-foreground">{name}</dt><dd className="m-0 min-w-0 [overflow-wrap:anywhere]"><Words text={cut(text, 600)} other={cut(other, 600)} /></dd></div>
                    ))}
                  </dl>
                  <div className="flex flex-wrap gap-2">
                    {([['a', `${names[0]} khớp`], ['b', `${names[1]} khớp`], ['none', 'Cả hai sai']] as const).map(([what, name]) => (
                      <Button key={what} size="sm" aria-pressed={saved(d.key) === what} variant={saved(d.key) === what ? 'primary' : 'outline'} className={cx('first-letter:uppercase')} onClick={() => judge(d.key, what)}>{name}</Button>
                    ))}
                  </div>
                </div>
              </Box>
            ))}
          </>
        )}
      </Ground>
    </>
  )
}
