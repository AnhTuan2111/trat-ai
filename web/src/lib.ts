// Cách viết số, giờ, ngày, JSON dùng chung cho cả web. Giờ hiện theo múi giờ Việt Nam dù máy người xem đặt múi giờ nào.

const VN = 7 * 3600
const two = (n: number) => String(n).padStart(2, '0')
const at = (ts: number) => new Date((ts + VN) * 1000)

export const num = (n: number) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, '.')
export const dec = (n: number, digits = 1) => n.toFixed(digits).replace('.', ',')
export const secs = (seconds: number) => (seconds < 0.05 ? 'dưới 0,1 giây' : `${dec(seconds)} giây`)
export const msText = (ms: number | null) => (ms === null ? '' : secs(ms / 1000))
export const pct = (value: number) => `${Math.round(value * 100)}%`

export const clock = (ts: number, full = false) => { const d = at(ts); return `${two(d.getUTCHours())}:${two(d.getUTCMinutes())}${full ? `:${two(d.getUTCSeconds())}` : ''}` }
export const dateText = (ts: number, year = true) => { const d = at(ts); return `${two(d.getUTCDate())}/${two(d.getUTCMonth() + 1)}${year ? `/${d.getUTCFullYear()}` : ''}` }
const dayNumber = (ts: number) => Math.floor((ts + VN) / 86400)
const now = () => Date.now() / 1000
export const isToday = (ts: number) => dayNumber(ts) === dayNumber(now())
// hôm nay thì chỉ ghi giờ, ngày khác thì ghi ngày
export const when = (ts: number) => (isToday(ts) ? clock(ts) : dateText(ts, at(ts).getUTCFullYear() !== at(now()).getUTCFullYear()))
export const today = () => { const d = at(now()); return `${d.getUTCFullYear()}-${two(d.getUTCMonth() + 1)}-${two(d.getUTCDate())}` }

// 2026-12-24 thành 24/12/2026; chữ không phải ngày thì giữ nguyên
export const vnDate = (iso: string | null | undefined) => (iso && /^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso.split('-').reverse().join('/') : iso ?? '')
export const isoDate = (text: string) => {
  const m = text.trim().match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/)
  return m ? `${m[3]}-${two(Number(m[2]))}-${two(Number(m[1]))}` : text.trim()
}

// gom danh sách theo ngày: hôm nay, hôm qua, trước đó; nhóm trống thì bỏ
export function byDay<T>(items: T[], ts: (item: T) => number): { name: string; items: T[] }[] {
  const base = dayNumber(now())
  const groups: { name: string; items: T[] }[] = [{ name: 'Hôm nay', items: [] }, { name: 'Hôm qua', items: [] }, { name: 'Trước đó', items: [] }]
  for (const item of items) groups[Math.min(2, Math.max(0, base - dayNumber(ts(item))))].items.push(item)
  return groups.filter((group) => group.items.length)
}

export const cut = (text: string, size: number) => {
  const plain = text.replace(/\s+/g, ' ').trim()
  return plain.length <= size ? plain : `${plain.slice(0, size).replace(/\s\S*$/, '').replace(/[ ,;]+$/, '')}…`
}

// so chữ bất kể hoa thường và dấu, cho các ô tìm
export const plain = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase()

// JSON thụt hai dấu cách; mục nằm gọn trong một dòng thì để một dòng, nên đọc được nhiều hơn trên một màn
export function dump(value: unknown, pad = 0, width = 72): string {
  const one = JSON.stringify(value)
  if (value === null || typeof value !== 'object') return one ?? 'null'
  const list = Array.isArray(value)
  const entries: [string | null, unknown][] = list ? (value as unknown[]).map((v) => [null, v]) : Object.entries(value).filter(([, v]) => v !== undefined)
  if (!entries.length) return list ? '[]' : '{}'
  if (pad && one.length + pad <= width) return one.replace(/("(?:[^"\\]|\\.)*")|([:,])/g, (_, text, mark) => text ?? `${mark} `)
  const inner = ' '.repeat(pad + 2)
  const body = entries.map(([key, v]) => `${inner}${key === null ? '' : `${JSON.stringify(key)}: `}${dump(v, pad + 2, width)}`).join(',\n')
  return `${list ? '[' : '{'}\n${body}\n${' '.repeat(pad)}${list ? ']' : '}'}`
}
