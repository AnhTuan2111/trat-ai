// Gắn label: hàng đợi các bộ nháp (chữ do model tự đọc, chờ người kiểm tra), và trang sửa từng dòng của một bộ.
// Kiểm tra xong thì gán split cho bộ; split lưu ở máy chủ (settings set_roles), bộ rời hàng đợi sang trang Dataset.
import { Check, ChevronLeft, ChevronRight, Search, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, formatDate, labelImageUrl, type LabelLine, type SetRole } from '../api'
import { Button, buttonClass, cx, Empty, ErrorNote, PageHeader, Panel, SkeletonRows, Table, Td } from '../components/ui'
import { ask } from '../components/Overlay'
import { ROLES } from '../meaning'
import { useLoad } from '../useLoad'

export function LabelsPage() {
  const { data: sets, error, reload } = useLoad(api.labelSets)
  const navigate = useNavigate()
  const queue = (sets ?? []).filter((set) => set.role === 'draft' || set.role === 'other')

  return (
    <>
      <PageHeader title="Gắn label" />
      <Panel title="Dataset chờ kiểm tra">
        {error && !sets ? (
          <ErrorNote message={error} onRetry={reload} />
        ) : !sets ? (
          <SkeletonRows rows={4} />
        ) : queue.length === 0 ? (
          <Empty title="Không có dataset nào chờ kiểm tra" action={<Link to="/try" className={buttonClass()}>Chạy thử một trang</Link>} />
        ) : (
          <Table head={['Dataset', 'Số dòng', 'Tạo lúc', '']}>
            {queue.map((set) => (
              <tr key={set.id} onClick={() => navigate(`/labels/edit?set=${encodeURIComponent(set.id)}`)} className="cursor-pointer hover:bg-paper">
                <Td>
                  <span className="block font-medium text-ink">{set.name}</span>
                  <span className="measured block text-xs text-muted">{set.id}</span>
                </Td>
                <Td className="measured">{set.count}</Td>
                <Td className="measured text-xs whitespace-nowrap text-muted">{formatDate(set.updated)}</Td>
                <Td className="text-right">
                  <Link to={`/labels/edit?set=${encodeURIComponent(set.id)}`} onClick={(event) => event.stopPropagation()} className={buttonClass('primary')}>
                    Kiểm tra
                  </Link>
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </>
  )
}

const PAGE = 40

// Một dòng: ảnh cắt, ô sửa chữ, nút xoá. Sửa xong bấm Enter hoặc bấm ra ngoài là lưu, lưu xong hiện dấu tích một lúc.
// Xoá không hỏi lại mà hiện thông báo có nút Hoàn tác (như Thư trên iPhone), vì hộp hỏi lại hay bị bấm OK theo quán tính.
function LabelRow({ set, line, onChanged }: { set: string; line: LabelLine; onChanged: () => void }) {
  const [text, setText] = useState(line.text)
  const [saved, setSaved] = useState(line.text)
  const [saving, setSaving] = useState(false)
  const [justSaved, setJustSaved] = useState(false)
  const changed = text !== saved

  useEffect(() => {
    if (!justSaved) return
    const timer = setTimeout(() => setJustSaved(false), 1600)
    return () => clearTimeout(timer)
  }, [justSaved])

  async function save() {
    if (!changed) return
    setSaving(true)
    try {
      await api.editLabel(set, line.index, text)
      setSaved(text)
      setJustSaved(true)
    } catch (error) {
      toast.error(`Chưa lưu được dòng ${line.index + 1}: ${(error as Error).message}`)
    } finally {
      setSaving(false)
    }
  }

  async function remove() {
    try {
      const removed = await api.deleteLabel(set, line.index)
      onChanged()
      toast(`Đã xoá dòng ${line.index + 1}`, {
        duration: 8000,
        action: {
          label: 'Hoàn tác',
          onClick: () => api.restoreLabel(set, removed).then(onChanged).catch((error) => toast.error((error as Error).message)),
        },
      })
    } catch (error) {
      toast.error((error as Error).message)
    }
  }

  return (
    <li className="group grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 px-4 py-2.5 md:grid-cols-[2rem_minmax(0,1fr)_minmax(0,1fr)_auto] md:gap-4">
      <span className="measured col-span-2 text-xs text-muted md:col-span-1">{String(line.index + 1).padStart(2, '0')}</span>
      <div className="col-span-2 overflow-hidden rounded-lg border border-line bg-sheet p-1 md:col-span-1">
        <img src={labelImageUrl(set, line.index, line.image)} alt={`Ảnh dòng ${line.index + 1}`} loading="lazy" className="max-h-14 max-w-full" />
      </div>
      <span className="relative">
        <input
          aria-label={`Chữ đúng của dòng ${line.index + 1}`}
          title={changed ? 'Chưa lưu: bấm Enter hoặc bấm ra ngoài ô' : undefined}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onBlur={save}
          onKeyDown={(event) => event.key === 'Enter' && save()}
          className={cx('input pr-9', changed && 'border-son', saving && 'opacity-60')}
        />
        <Check
          aria-hidden
          className={cx(
            'pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-ok transition-[opacity,transform] duration-(--dur-slide) ease-(--ease-ios)',
            justSaved ? 'scale-100 opacity-100' : 'scale-50 opacity-0',
          )}
        />
        <span className="visually-hidden" aria-live="polite">{justSaved ? 'Đã lưu' : ''}</span>
      </span>
      <Button
        variant="ghost"
        className="w-9 px-0! text-muted opacity-50 group-focus-within:opacity-100 group-hover:opacity-100 hover:bg-son-soft hover:text-son"
        aria-label={`Xoá dòng ${line.index + 1}`}
        title="Xoá dòng này khỏi dataset"
        onClick={remove}
      >
        <Trash2 className="size-4" aria-hidden />
      </Button>
    </li>
  )
}

// Gán split là việc dời cả bộ sang chỗ khác (Nháp ở Gắn label, Train, Val, Test ở Dataset), nên chọn xong phải bấm Gán,
// không đổi ngay khi chọn như tab lọc. Gán vào Test thì hỏi lại vì bộ test không được dùng để train.
function SplitPicker({ set, role, onChanged }: { set: string; role: SetRole; onChanged: () => void }) {
  const [next, setNext] = useState<SetRole>(role)
  const [busy, setBusy] = useState(false)
  useEffect(() => setNext(role), [role])

  async function apply() {
    if (next === 'test' && !(await ask({ title: 'Gán dataset này vào Test?', body: 'Tập test chỉ dùng để chấm điểm, không dùng để train.', ok: 'Gán vào Test' }))) return
    setBusy(true)
    try {
      await api.setRole(set, next)
      const before = role
      onChanged()
      toast.success(`Đã gán vào ${ROLES[next].name}`, {
        action: { label: 'Hoàn tác', onClick: () => api.setRole(set, before).then(onChanged) },
      })
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex items-center gap-2">
      <select className="input w-36!" aria-label="Split của dataset này" value={next} onChange={(event) => setNext(event.target.value as SetRole)}>
        {(['draft', 'train', 'val', 'test'] as SetRole[]).map((option) => (
          <option key={option} value={option}>{ROLES[option].name}</option>
        ))}
      </select>
      <Button variant="primary" disabled={next === role} busy={busy} onClick={apply}>Gán split</Button>
    </div>
  )
}

export function LabelEditorPage() {
  const [params] = useSearchParams()
  const set = params.get('set') ?? ''
  const [offset, setOffset] = useState(0)
  const [query, setQuery] = useState('')
  const lines = useLoad(() => api.labelLines(set, offset, PAGE, query), [set, offset, query])
  const sets = useLoad(api.labelSets)
  const info = sets.data?.find((item) => item.id === set)
  const data = lines.data
  const back = info && info.role !== 'draft' && info.role !== 'other' ? { to: '/datasets', label: 'Dataset' } : { to: '/labels', label: 'Gắn label' }

  return (
    <>
      <Link to={back.to} className="mb-4 inline-flex items-center gap-1.5 text-ink-2 hover:text-son">
        <ChevronLeft className="size-4" aria-hidden /> {back.label}
      </Link>
      <PageHeader
        title={info?.name ?? set}
        description={<span className="measured text-xs">{set}</span>}
        action={info && <SplitPicker set={set} role={info.role} onChanged={sets.reload} />}
      />
      <Panel
        title={data ? <span className="measured text-sm font-normal text-ink-2">{data.total ? offset + 1 : 0}-{Math.min(offset + PAGE, data.total)} / {data.total}</span> : ' '}
        action={
          <span className="flex flex-wrap items-center gap-2">
            <span className="relative">
              <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted" aria-hidden />
              <input
                aria-label="Tìm"
                placeholder="Tìm"
                value={query}
                onChange={(event) => { setQuery(event.target.value); setOffset(0) }}
                className="input w-52 pl-8"
              />
            </span>
            <Button aria-label="Trang trước" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
              <ChevronLeft className="size-4" aria-hidden />
            </Button>
            <Button aria-label="Trang sau" disabled={!data || offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>
              <ChevronRight className="size-4" aria-hidden />
            </Button>
          </span>
        }
      >
        {lines.error && !data ? (
          <ErrorNote message={lines.error} onRetry={lines.reload} />
        ) : !data ? (
          <SkeletonRows rows={6} columns={3} />
        ) : data.items.length ? (
          <ol className="divide-y divide-line">
            {data.items.map((line) => (
              <LabelRow key={`${set}-${line.index}-${line.image}-${line.text}`} set={set} line={line} onChanged={lines.reload} />
            ))}
          </ol>
        ) : (
          <Empty title={query ? 'Không có dòng nào khớp' : 'Dataset này trống'} />
        )}
      </Panel>
    </>
  )
}
