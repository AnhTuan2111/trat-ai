// Kết quả một lần chạy, chia hai khối như màn Chạy thử trong Figma: ảnh trang có khung đè lên (PageOverlay) và danh
// sách những gì model tìm được (ItemList). Trang cha giữ hai chỉ số: mục đang rê chuột (active) và mục đã bấm chọn
// (selected). Mục đã chọn mở ra đủ chữ trong danh sách; bấm khung trên ảnh cũng chọn mục đó và cuộn danh sách tới nó.
import { Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { ResultItem, Run } from '../api'
import { Chip, cx } from './ui'

// khung dòng chữ màu son như con dấu; các loại khác giữ màu riêng (--color-mark-*) để phân biệt trên cùng một trang
const COLORS: Record<ResultItem['kind'], string> = {
  line: 'var(--color-son)',
  number: 'var(--color-mark-number)',
  date: 'var(--color-mark-date)',
  point: 'var(--color-mark-point)',
  seal: 'var(--color-mark-seal)',
}

export const KIND_NAME: Record<ResultItem['kind'], string> = {
  line: 'Dòng chữ',
  number: 'Dòng số',
  date: 'Dòng ngày',
  point: 'Chỗ điền',
  seal: 'Con dấu',
}

const two = (n: number) => String(n).padStart(2, '0')
const decimal = (n: number) => n.toFixed(2).replace('.', ',')

type Pick = {
  run: Run
  active: number | null
  selected: number | null
  onActive: (index: number | null) => void
  onSelect: (index: number | null) => void
}

export function PageOverlay({ run, active, selected, onActive, onSelect }: Pick) {
  const items = run.items ?? []
  const image = run.image!
  const stroke = Math.max(2, image.width / 500)
  const tag = Math.max(18, image.width / 45)

  return (
    <div className="relative mx-auto" style={{ maxWidth: image.width }}>
      <img src={image.url} alt="Trang đã chạy" className="block w-full bg-sheet shadow-sm" />
      <svg viewBox={`0 0 ${image.width} ${image.height}`} className="absolute inset-0 size-full" role="img" aria-label="Các khung model tìm được trên trang">
        {items.map((item, index) => {
          const color = COLORS[item.kind]
          const on = (active ?? selected) === index
          if (item.point) {
            return (
              <circle key={index} cx={item.point[0]} cy={item.point[1]} r={on ? stroke * 5 : stroke * 3.5} style={{ fill: color }}
                className="cursor-pointer" onMouseEnter={() => onActive(index)} onMouseLeave={() => onActive(null)}
                onClick={() => onSelect(selected === index ? null : index)} />
            )
          }
          const [x0, y0, x1, y1] = item.box!
          return (
            <g key={index} className="cursor-pointer" onMouseEnter={() => onActive(index)} onMouseLeave={() => onActive(null)} onClick={() => onSelect(selected === index ? null : index)}>
              <rect x={x0} y={y0} width={x1 - x0} height={y1 - y0}
                style={{ stroke: color, fill: on ? color : 'transparent', fillOpacity: 0.12 }} strokeWidth={on ? stroke * 1.6 : stroke} />
              {on && (
                <g className="icon-in" style={{ transformOrigin: `${x0}px ${y0}px`, transformBox: 'view-box' }}>
                  <rect x={x0 - stroke / 2} y={y0 - tag - stroke} width={tag * 1.5} height={tag} rx={tag / 6} style={{ fill: color }} />
                  <text x={x0 - stroke / 2 + tag * 0.75} y={y0 - stroke - tag * 0.28} textAnchor="middle" fontSize={tag * 0.62}
                    style={{ fill: 'var(--color-sheet)', fontFamily: 'var(--font-mono)', fontWeight: 600 }}>{two(index + 1)}</text>
                </g>
              )}
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export function ItemList({ run, active, selected, onActive, onSelect }: Pick) {
  const items = run.items ?? []
  const [query, setQuery] = useState('')
  const list = useRef<HTMLUListElement>(null)
  // chọn từ khung trên ảnh thì cuộn danh sách tới dòng đó
  useEffect(() => {
    if (selected === null) return
    list.current?.querySelector(`[data-index="${selected}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [selected])
  const needle = query.trim().toLowerCase()
  const shown = items.map((item, index) => ({ item, index }))
    .filter(({ item }) => !needle || (item.text ?? item.label ?? '').toLowerCase().includes(needle))
  const lines = items.every((item) => item.kind === 'line')

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1.5">
      <label className="relative mb-1.5 block">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
        <input className="input pl-9" placeholder={`Tìm trong ${items.length} ${lines ? 'dòng' : 'mục'}`} value={query} onChange={(event) => setQuery(event.target.value)} />
      </label>
      {!items.length && <p className="px-1 py-4 text-muted">Model không trả về khung nào trên trang này.</p>}
      <ul ref={list} className="min-h-0 flex-1 space-y-1.5 overflow-y-auto">
        {shown.map(({ item, index }) => (
          <li key={index} data-index={index}>
            <button
              type="button"
              aria-expanded={selected === index}
              title={selected === index ? undefined : 'Bấm để xem đủ chữ'}
              onMouseEnter={() => onActive(index)}
              onMouseLeave={() => onActive(null)}
              onClick={() => onSelect(selected === index ? null : index)}
              className={cx(
                'press flex w-full items-start gap-3 rounded-lg px-4 py-[9px] text-left',
                'focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-son',
                selected === index ? 'bg-son-soft' : active === index ? 'bg-sunken' : 'hover:bg-sunken',
              )}
            >
              <span className="measured shrink-0 pt-px text-xs font-medium" style={{ color: COLORS[item.kind] }}>{two(index + 1)}</span>
              <span data-open={selected === index} className={cx('expand-text min-w-0 flex-1 text-ink', selected === index && 'font-medium')}>
                {item.text ?? item.label ?? KIND_NAME[item.kind]}
                {!lines && item.text && <span className="ml-2 text-xs text-muted">{item.label ?? KIND_NAME[item.kind]}</span>}
              </span>
              {item.filled !== undefined && <Chip tone={item.filled ? 'ok' : 'plain'}>{item.filled ? 'đã điền' : 'còn trống'}</Chip>}
              {item.score !== undefined && <span className="measured shrink-0 pt-px text-xs font-normal text-muted">{decimal(item.score)}</span>}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
