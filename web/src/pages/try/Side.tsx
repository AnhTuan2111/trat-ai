// Cột trái của trang Chạy thử (Figma: Model switcher, Input item, Menu item): chọn model, thêm đầu vào, danh sách đầu vào theo ngày.
// Model đọc tệp dùng chung một kho tệp; model nhận dữ liệu có danh sách riêng.
import { Check, ChevronsUpDown, Download, Ellipsis, ListChecks, PanelLeft, Pencil, Plus, Search, Trash2, Upload } from 'lucide-react'
import { useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { ACCEPT } from '../../components/DropZone'
import { CheckBox, MenuItem, Popover } from '../../components/kit'
import { buttonClass, cx, IconButton, Spinner } from '../../components/ui'
import { byDay, plain } from '../../lib'
import { GROUPS, modelTitle, type ModelMeta } from '../../models'
import type { ModelId } from '../../api'

export type SideItem = { id: string; name: string; meta: string; ts: number; running?: boolean }

const NEW_NAMES: Partial<Record<ModelId, string>> = { 'trat-search': 'Câu hỏi mới', 'trat-draft': 'Bản nháp mới', 'trat-chat': 'Cuộc mới' }
export const newName = (id: ModelId) => NEW_NAMES[id] ?? 'Văn bản khác'

export function ModelPicker({ model, onChange, compact }: { model: ModelId; onChange: (id: ModelId) => void; compact?: boolean }) {
  return (
    <Popover label="Chọn model" width={416} className="p-2" trigger={(open, toggle) => (
      <button type="button" aria-haspopup="listbox" aria-expanded={open} onClick={toggle}
        className={cx('press flex min-w-0 items-center gap-2 border border-input text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-primary', open ? 'bg-muted' : 'bg-background',
          compact ? 'h-9 shrink-0 rounded-lg px-3' : 'w-full rounded-[10px] px-3 py-2')}>
        <span className={cx('min-w-0 flex-1', compact && 'flex items-baseline gap-2')}>
          <span className="block truncate text-[15px] leading-[22px] font-semibold">{modelTitle(model)}</span>
          <span className={cx('measured block text-xs text-muted-foreground', compact && 'max-xl:hidden')}>{model}</span>
        </span>
        <ChevronsUpDown className="size-4 shrink-0" aria-hidden />
      </button>
    )}>
      {(close) => GROUPS.map((group) => (
        <div key={group.name} role="group" aria-label={group.name}>
          <p className="px-3 pt-3 pb-1 text-xs font-medium text-muted-foreground">{group.name}</p>
          {group.models.map((m) => (
            <button key={m.id} type="button" role="option" aria-selected={m.id === model} onClick={() => { onChange(m.id); close() }}
              className="flex w-full items-center gap-2.5 rounded-lg px-3 py-[9px] text-left hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary">
              <span className="w-4">{m.id === model && <Check className="size-4 text-primary" aria-hidden />}</span>
              <span className={cx('flex-1 text-sm', m.id === model && 'font-semibold')}>{m.title}</span>
              <span className="measured text-xs text-muted-foreground">{m.id}</span>
            </button>
          ))}
        </div>
      ))}
    </Popover>
  )
}

function Rename({ name, onDone }: { name: string; onDone: (name: string | null) => void }) {
  const [text, setText] = useState(name)
  const key = (event: KeyboardEvent) => {
    if (event.key === 'Enter') onDone(text.trim() && text !== name ? text : null)
    if (event.key === 'Escape') onDone(null)
  }
  return (
    <input autoFocus aria-label="Tên mới" className="input h-9 text-[13px]" value={text} onChange={(event) => setText(event.target.value)} onKeyDown={key}
      onBlur={() => onDone(text.trim() && text !== name ? text : null)} onFocus={(event) => { const dot = name.lastIndexOf('.'); event.target.setSelectionRange(0, dot > 0 ? dot : name.length) }} />
  )
}

export function Side({ meta, items, current, picked, onPicked, onModel, onOpen, onNew, onUpload, uploading, onRename, onDelete, download, onHide }: {
  meta: ModelMeta
  items: SideItem[] | null
  current: string | null
  // khác null là đang chọn nhiều tệp
  picked: string[] | null
  onPicked: (ids: string[] | null) => void
  onModel: (id: ModelId) => void
  onOpen: (id: string) => void
  onNew: () => void
  onUpload: (files: File[]) => void
  uploading: boolean
  onRename: (id: string, name: string) => void
  onDelete: (item: SideItem) => void
  download?: (id: string) => string
  onHide: () => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const [find, setFind] = useState<string | null>(null)
  const [renaming, setRenaming] = useState<string | null>(null)
  const files = meta.kind === 'file'
  const seen = items?.filter((item) => !find || plain(item.name).includes(plain(find))) ?? []
  const toggle = (id: string) => onPicked(picked!.includes(id) ? picked!.filter((x) => x !== id) : [...picked!, id])

  let list: ReactNode
  if (!items) list = <div className="space-y-2 p-2.5">{[1, 2, 3, 4].map((n) => <span key={n} className="skeleton block h-9" />)}</div>
  else if (!items.length) list = <p className="px-2.5 py-3 text-xs text-muted-foreground">{files ? 'Chưa có tệp nào' : 'Chưa thử lần nào'}</p>
  else if (!seen.length) list = <p className="px-2.5 py-3 text-xs text-muted-foreground">Không có tên nào khớp</p>
  else {
    list = byDay(seen, (item) => item.ts).map((group) => (
      <div key={group.name}>
        <p className="px-2.5 pt-2.5 pb-1 text-xs font-medium text-muted-foreground">{group.name}</p>
        {group.items.map((item) => {
          if (renaming === item.id) return <div key={item.id} className="py-1"><Rename name={item.name} onDone={(name) => { setRenaming(null); if (name) onRename(item.id, name) }} /></div>
          const on = picked ? picked.includes(item.id) : item.id === current
          return (
            <div key={item.id} className={cx('group/item relative flex items-center rounded-lg', on ? 'bg-muted' : 'hover:bg-card')}>
              <button type="button" title={item.name.length > 30 ? item.name : undefined} aria-current={!picked && on ? 'true' : undefined} role={picked ? 'checkbox' : undefined} aria-checked={picked ? on : undefined}
                onClick={() => (picked ? toggle(item.id) : onOpen(item.id))}
                className="flex min-w-0 flex-1 items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary">
                {picked && <CheckBox on={on} />}
                <span className="min-w-0 flex-1">
                  <span className={cx('block truncate text-[13px] leading-5', !picked && on ? 'font-semibold' : 'font-medium')}>{item.name}</span>
                  <span className={cx('block truncate text-xs', item.running ? 'text-primary' : 'text-muted-foreground')}>{item.meta}</span>
                </span>
              </button>
              {!picked && (
                <Popover label={`Việc với ${item.name}`} width={212} align="left" trigger={(open, press) => (
                  <button type="button" aria-label={`Đổi tên, xoá ${item.name}`} aria-expanded={open} onClick={press}
                    className={cx('press mr-1 grid size-7 shrink-0 place-items-center rounded-md hover:bg-border focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-primary group-hover/item:opacity-100 max-lg:opacity-100', open ? 'opacity-100' : 'opacity-0')}>
                    <Ellipsis className="size-4" aria-hidden />
                  </button>
                )}>
                  {(close) => (
                    <>
                      <MenuItem icon={<Pencil aria-hidden />} onClick={() => { close(); setRenaming(item.id) }}>Đổi tên</MenuItem>
                      {download && <a href={download(item.id)} download onClick={close} className="flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] no-underline hover:bg-muted"><Download className="size-4" aria-hidden />Tải về</a>}
                      {files && <MenuItem icon={<ListChecks aria-hidden />} onClick={() => { close(); onPicked([item.id]) }}>Chọn nhiều tệp</MenuItem>}
                      <MenuItem danger icon={<Trash2 aria-hidden />} onClick={() => { close(); onDelete(item) }}>{files ? 'Xoá tệp và kết quả' : 'Xoá cùng kết quả'}</MenuItem>
                    </>
                  )}
                </Popover>
              )}
            </div>
          )
        })}
      </div>
    ))
  }

  return (
    <aside aria-label="Đầu vào" className="flex w-[264px] shrink-0 flex-col border-r border-border bg-background max-lg:w-full max-lg:border-r-0 max-lg:border-b">
      <div className="flex flex-col gap-2.5 p-3 pb-1.5">
        <ModelPicker model={meta.id} onChange={onModel} />
        <div className="flex items-center gap-1">
          {files ? (
            <>
              <input ref={input} type="file" multiple hidden accept={ACCEPT} onChange={(event) => { onUpload([...(event.target.files ?? [])]); event.target.value = '' }} />
              <button type="button" disabled={uploading} onClick={() => input.current?.click()} className={buttonClass('outline', 'md', 'min-w-0 flex-1')}>
                {uploading ? <Spinner /> : <Upload className="size-4" aria-hidden />}{uploading ? 'Đang tải lên' : 'Tải tệp lên'}
              </button>
            </>
          ) : <button type="button" onClick={onNew} className={buttonClass('outline', 'md', 'min-w-0 flex-1')}><Plus className="size-4" aria-hidden />{newName(meta.id)}</button>}
          <IconButton label="Tìm trong danh sách" aria-pressed={find !== null} onClick={() => setFind(find === null ? '' : null)}><Search className="size-4" aria-hidden /></IconButton>
          <IconButton label="Ẩn cột này" className="max-lg:hidden" onClick={onHide}><PanelLeft className="size-4" aria-hidden /></IconButton>
        </div>
        {find !== null && <input autoFocus type="search" aria-label="Tìm theo tên" placeholder="Tìm theo tên" className="input h-[34px] text-[13px]" value={find} onChange={(event) => setFind(event.target.value)} onKeyDown={(event) => { if (event.key === 'Escape') setFind(null) }} />}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-3 max-lg:max-h-60">{list}</div>
    </aside>
  )
}
