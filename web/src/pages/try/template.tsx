// Sửa khuôn biểu mẫu của trat-form (Figma: Edit template): tên trường, khoá trong JSON, kiểu, lời dặn thêm cho model. Khuôn lưu ở máy chủ, dùng chung.
import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import type { Template, TemplateField } from '../../api'
import { Json } from '../../components/Json'
import { Box, Modal, Select, TextArea, Title } from '../../components/kit'
import { ask } from '../../components/Overlay'
import { Button, IconButton } from '../../components/ui'
import { plain } from '../../lib'

const TYPES: { id: TemplateField['type']; name: string }[] = [{ id: 'text', name: 'Chữ' }, { id: 'date', name: 'Ngày' }, { id: 'number', name: 'Số' }]
const field = (): TemplateField => ({ name: '', key: '', type: 'text', note: '' })
export const blankTemplate = (): Template => ({ id: `khuon-${Date.now().toString(36)}`, name: '', groups: [{ title: 'Thông tin chung', key: null, fields: [field()] }] })
export function countFields(t: Template) {
  const own = t.groups.filter((g) => !g.key).reduce((n, g) => n + g.fields.length, 0)
  const lists = t.groups.filter((g) => g.key).length
  return `${own} trường${lists ? ` và ${lists} danh sách` : ''}`
}

// Ngày ký thành ngayKy
const keyOf = (name: string) => plain(name).replace(/[^a-z0-9]+/g, ' ').trim().split(' ').map((w, i) => (i ? w.charAt(0).toUpperCase() + w.slice(1) : w)).join('')

type Schema = { type?: string | string[]; properties?: Record<string, Schema>; items?: Schema; description?: string; title?: string; format?: string }
function fromSchema(schema: Schema): Template['groups'] {
  const base: Schema = (schema as { json_schema?: { schema: Schema } }).json_schema?.schema ?? (schema as { schema?: Schema }).schema ?? schema
  if (!base.properties) throw new Error('JSON này không có mục properties')
  const one = (key: string, s: Schema): TemplateField => ({
    key, name: s.title ?? s.description ?? key, note: s.title && s.description ? s.description : '',
    type: [s.type].flat().some((t) => t === 'number' || t === 'integer') ? 'number' : s.format === 'date' || /date/i.test(key) ? 'date' : 'text',
  })
  const own = Object.entries(base.properties).filter(([, s]) => !s.items && !s.properties).map(([key, s]) => one(key, s))
  const lists = Object.entries(base.properties).filter(([, s]) => s.items?.properties)
    .map(([key, s]) => ({ title: s.title ?? s.description ?? key, key, fields: Object.entries(s.items!.properties!).map(([k, v]) => one(k, v)) }))
  return [...(own.length ? [{ title: 'Thông tin chung', key: null, fields: own }] : []), ...lists]
}

function toSchema(t: Template) {
  const types = { text: ['string', 'null'], date: ['string', 'null'], number: ['number', 'null'] }
  const properties: Record<string, unknown> = {}
  for (const g of t.groups) {
    const own = Object.fromEntries(g.fields.filter((f) => f.key).map((f) => [f.key, { type: types[f.type] }]))
    if (g.key) properties[g.key] = { type: 'array', items: { type: 'object', properties: own } }
    else Object.assign(properties, own)
  }
  return { type: 'object', properties }
}

export function TemplateEditor({ start, fresh, onSave, onCancel, onDelete }: { start: Template; fresh: boolean; onSave: (t: Template) => Promise<void>; onCancel: () => void; onDelete: () => Promise<void> }) {
  const [t, setT] = useState(start)
  const [dialog, setDialog] = useState<'schema' | 'paste' | null>(null)
  const [paste, setPaste] = useState('')
  const [busy, setBusy] = useState(false)
  const setGroup = (i: number, change: Partial<Template['groups'][number]>) => setT({ ...t, groups: t.groups.map((g, k) => (k === i ? { ...g, ...change } : g)) })
  const setField = (i: number, j: number, change: Partial<TemplateField>) => setGroup(i, { fields: t.groups[i].fields.map((f, k) => (k === j ? { ...f, ...change } : f)) })

  async function save() {
    const next = { ...t, name: t.name.trim(), groups: t.groups.map((g) => ({ ...g, fields: g.fields.filter((f) => f.name.trim()).map((f) => ({ ...f, name: f.name.trim(), key: f.key.trim() || keyOf(f.name) })) })).filter((g) => g.fields.length) }
    const keys = [...next.groups.filter((g) => !g.key).flatMap((g) => g.fields.map((f) => f.key)), ...next.groups.filter((g) => g.key).map((g) => g.key!)]
    const twice = keys.find((k, i) => keys.indexOf(k) !== i) ?? next.groups.filter((g) => g.key).map((g) => g.fields.map((f) => f.key).find((k, i, all) => all.indexOf(k) !== i)).find(Boolean)
    if (!next.name) { toast.error('Đặt tên cho khuôn trước khi lưu'); return }
    if (!next.groups.length) { toast.error('Khuôn cần ít nhất một trường'); return }
    if (twice) { toast.error(`Khoá ${twice} dùng hai lần, đổi một chỗ`); return }
    setBusy(true)
    try { await onSave(next) } catch (error) { toast.error((error as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-muted px-8 py-7 pb-16">
      <div className="mx-auto max-w-[1112px] space-y-5">
        <div className="flex flex-wrap items-center gap-2.5">
          <Title className="flex-1">{fresh ? 'Khuôn mới' : 'Sửa khuôn'}</Title>
          <Button onClick={() => setDialog('schema')}>Xem JSON schema</Button>
          <Button onClick={() => setDialog('paste')}>Dán JSON schema</Button>
          {!fresh && <Button variant="danger" onClick={async () => { if (await ask({ title: `Xoá khuôn ${start.name}?`, body: 'Các lần đã chạy vẫn giữ kết quả.', ok: 'Xoá khuôn', danger: true })) onDelete() }}>Xoá khuôn</Button>}
          <Button onClick={onCancel}>Thôi</Button>
          <Button variant="primary" busy={busy} onClick={save}>Lưu khuôn</Button>
        </div>
        <input aria-label="Tên khuôn" placeholder="Tên khuôn, ví dụ Đơn xin nghỉ phép" className="input h-11 text-base font-semibold" value={t.name} onChange={(event) => setT({ ...t, name: event.target.value })} />
        {t.groups.map((group, i) => (
          <Box key={i}>
            <div className="flex flex-wrap items-center gap-2.5 border-b border-border px-5 py-3">
              <input aria-label="Tên nhóm" className="input h-8 w-56 text-[15px] font-semibold" value={group.title} onChange={(event) => setGroup(i, { title: event.target.value, ...(group.key !== null && group.key === keyOf(group.title) ? { key: keyOf(event.target.value) } : {}) })} />
              {group.key !== null ? <><span className="text-[13px] text-muted-foreground">Danh sách, khoá</span><input aria-label="Khoá của danh sách" className="input measured h-8 w-44 text-[13px]" value={group.key} onChange={(event) => setGroup(i, { key: event.target.value })} /></> : <span className="text-[13px] text-muted-foreground">Mỗi tờ đơn một lần</span>}
              <span className="flex-1" />
              {t.groups.length > 1 && <IconButton label={`Bỏ nhóm ${group.title}`} onClick={() => setT({ ...t, groups: t.groups.filter((_, k) => k !== i) })}><Trash2 className="size-4" aria-hidden /></IconButton>}
            </div>
            <div className="overflow-x-auto">
              <div className="min-w-[760px]">
                <div className="grid grid-cols-[1.1fr_1fr_110px_1.6fr_32px] gap-2.5 px-5 pt-3 pb-1 text-xs font-medium text-muted-foreground"><span>Tên trường</span><span>Khoá trong JSON</span><span>Kiểu</span><span>Dặn thêm cho model</span><span /></div>
                {group.fields.map((f, j) => (
                  <div key={j} className="grid grid-cols-[1.1fr_1fr_110px_1.6fr_32px] items-center gap-2.5 px-5 py-1.5">
                    <input aria-label="Tên trường" className="input text-[13px] font-semibold" value={f.name} onChange={(event) => setField(i, j, { name: event.target.value, ...(f.key === keyOf(f.name) ? { key: keyOf(event.target.value) } : {}) })} />
                    <input aria-label="Khoá trong JSON" className="input measured text-[13px]" value={f.key} onChange={(event) => setField(i, j, { key: event.target.value.replace(/[^\w]/g, '') })} />
                    <Select label="Kiểu" value={f.type} options={TYPES} onChange={(type) => setField(i, j, { type })} />
                    <input aria-label="Dặn thêm" className="input text-[13px]" value={f.note ?? ''} onChange={(event) => setField(i, j, { note: event.target.value })} />
                    <IconButton label={`Bỏ trường ${f.name}`} onClick={() => setGroup(i, { fields: group.fields.filter((_, k) => k !== j) })}><Trash2 className="size-4" aria-hidden /></IconButton>
                  </div>
                ))}
              </div>
            </div>
            <button type="button" onClick={() => setGroup(i, { fields: [...group.fields, field()] })} className="press mt-1 flex items-center gap-2 px-5 py-3 text-sm font-medium hover:text-primary"><Plus className="size-4" aria-hidden />Thêm trường</button>
          </Box>
        ))}
        <Button onClick={() => setT({ ...t, groups: [...t.groups, { title: 'Danh sách mới', key: 'danhSachMoi', fields: [field()] }] })}><Plus className="size-4" aria-hidden />Thêm danh sách</Button>
      </div>
      {dialog === 'schema' && <Modal title="JSON schema gửi kèm request" width={620} onClose={() => setDialog(null)} footer={<Button variant="primary" onClick={() => setDialog(null)}>Xong</Button>}><div className="max-h-[60vh] overflow-auto rounded-lg bg-card p-4"><Json value={toSchema(t)} /></div></Modal>}
      {dialog === 'paste' && (
        <Modal title="Dán JSON schema" width={620} onClose={() => setDialog(null)} footer={<><Button onClick={() => setDialog(null)}>Thôi</Button><Button variant="primary" disabled={!paste.trim()} onClick={() => {
          try { setT({ ...t, groups: fromSchema(JSON.parse(paste)) }); setDialog(null) } catch (error) { toast.error(`Không đọc được: ${(error as Error).message}`) }
        }}>Dùng schema này</Button></>}>
          <p className="text-sm text-muted-foreground">Các trường đang có trong khuôn sẽ được thay bằng các trường trong schema.</p>
          <TextArea aria-label="JSON schema" min={10} className="measured text-[13px]" value={paste} onChange={(event) => setPaste(event.target.value)} />
        </Modal>
      )}
    </div>
  )
}
