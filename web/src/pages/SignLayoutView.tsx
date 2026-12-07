// Kết quả trat-sign-layout trên trang Chạy thử (issue #31), làm theo màn ký của hệ thống quản lý văn bản: các trang đã gửi
// xếp dọc, mỗi vùng Trát trả là một ô đỏ mờ có nhãn loại ở góc trên, rê chuột thì hiện độ tin cậy. Thanh công cụ có
// "Vị trí k/n" (bấm trước, sau thì cuộn tới ô và cho ô nhấp nháy), phóng to, thu nhỏ, bật tắt vùng. Toạ độ vùng theo phần
// trăm trang nên không phụ thuộc cỡ ảnh.
import { Calendar, Check, ChevronDown, ChevronUp, Eye, EyeOff, ListOrdered, Minus, Paperclip, PenLine, Plus, Stamp } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { pageUrl, type FileItem } from '../api'
import { Button } from '../components/ui'

export type Zone = { page: number; kind: string; box: [number, number, number, number]; confidence: number }
export type ZoneFocus = { index: number; token: number } | null

export const ZONE_KIND: Record<string, { name: string; icon: typeof PenLine }> = {
  SIGN: { name: 'Chữ ký', icon: PenLine },
  STAMP: { name: 'Con dấu', icon: Stamp },
  NUMBER: { name: 'Ô số', icon: ListOrdered },
  DATE: { name: 'Ô ngày', icon: Calendar },
  INITIAL: { name: 'Ký nháy', icon: Check },
  ATTACH_REF: { name: 'Kèm theo', icon: Paperclip },
}
const ZOOMS = [50, 75, 100, 125, 150, 200]
export const decimal = (n: number) => n.toFixed(2).replace('.', ',')

export function zoneTitle(zone: Zone) {
  return `${ZONE_KIND[zone.kind]?.name ?? zone.kind}, trang ${zone.page}, độ tin cậy ${decimal(zone.confidence)}`
}

function ZoneBox({ zone, index, active, pulse, onPick }: { zone: Zone; index: number; active: boolean; pulse: number; onPick: () => void }) {
  const [x0, y0, x1, y1] = zone.box
  const kind = ZONE_KIND[zone.kind]
  const Icon = kind?.icon ?? PenLine
  return (
    <button
      type="button"
      key={pulse}
      data-zone-index={index}
      title={zoneTitle(zone)}
      onClick={onPick}
      className={`zone group absolute rounded-[2px] ${active ? 'zone-active' : ''} ${pulse ? 'zone-pulse' : ''}`}
      style={{ left: `${x0}%`, top: `${y0}%`, width: `${x1 - x0}%`, height: `${y1 - y0}%` }}
    >
      <span className="zone-tag pointer-events-none absolute bottom-full left-[-1.5px] mb-px flex items-center gap-1 rounded-t-[3px] px-1 text-[10px] leading-[14px] font-semibold whitespace-nowrap">
        <Icon className="size-2.5" aria-hidden />
        {kind?.name ?? zone.kind}
      </span>
    </button>
  )
}

export function SignLayoutView({ file, pages, zones, focus, onFocus }: {
  file: FileItem
  pages: number[]
  zones: Zone[]
  focus: ZoneFocus
  onFocus: (index: number) => void
}) {
  const [zoom, setZoom] = useState(100)
  const [shown, setShown] = useState(true)
  const scroller = useRef<HTMLDivElement>(null)
  const current = focus?.index ?? -1

  // chọn một vùng (ở đây hay ở tab Trường) thì cuộn tới ô đó, đặt ô vào giữa khung xem
  useEffect(() => {
    if (!focus || !shown) return
    const box = scroller.current?.querySelector<HTMLElement>(`[data-zone-index="${focus.index}"]`)
    box?.scrollIntoView({ block: 'center', inline: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  }, [focus, shown])

  const step = (delta: number) => {
    if (!zones.length) return
    onFocus(current < 0 ? (delta > 0 ? 0 : zones.length - 1) : (current + delta + zones.length) % zones.length)
  }
  const zoomBy = (delta: number) => setZoom(ZOOMS[Math.min(ZOOMS.length - 1, Math.max(0, ZOOMS.indexOf(zoom) + delta))])

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 border-b border-line bg-surface px-3 py-2">
        <span className="measured min-w-24 text-[13px] text-ink-2">
          Vị trí {zones.length ? `${current + 1}/${zones.length}` : '0/0'}
        </span>
        <IconButton label="Vị trí trước" disabled={!zones.length || !shown} onClick={() => step(-1)}><ChevronUp className="size-4" /></IconButton>
        <IconButton label="Vị trí sau" disabled={!zones.length || !shown} onClick={() => step(1)}><ChevronDown className="size-4" /></IconButton>
        <span className="flex-1" />
        <IconButton label="Thu nhỏ" disabled={zoom === ZOOMS[0]} onClick={() => zoomBy(-1)}><Minus className="size-4" /></IconButton>
        <span className="measured w-11 text-center text-[13px] text-ink-2">{zoom}%</span>
        <IconButton label="Phóng to" disabled={zoom === ZOOMS.at(-1)} onClick={() => zoomBy(1)}><Plus className="size-4" /></IconButton>
        <IconButton label={shown ? 'Ẩn vùng' : 'Hiện vùng'} pressed={!shown} onClick={() => setShown(!shown)}>
          {shown ? <Eye className="size-4" /> : <EyeOff className="size-4" />}
        </IconButton>
      </div>
      <div ref={scroller} className="max-h-[78vh] overflow-auto bg-sunken p-4">
        <div className="mx-auto space-y-5" style={{ width: `min(${(700 * zoom) / 100}px, ${zoom}%)` }}>
          {pages.map((index) => {
            const number = index + 1
            return (
              <section key={index} aria-label={`Trang ${number}`}>
                <p className="mb-1.5 text-xs text-muted">Trang {number}/{file.pages}</p>
                <div className="relative bg-sheet shadow-sm">
                  <img src={pageUrl(file, index, true)} alt={`Trang ${number}`} className="block w-full" draggable={false} />
                  {shown && zones.map((zone, i) => {
                    if (zone.page !== number) return null
                    return <ZoneBox key={i} zone={zone} index={i} active={i === current} pulse={i === current ? focus?.token ?? 0 : 0} onPick={() => onFocus(i)} />
                  })}
                </div>
              </section>
            )
          })}
        </div>
      </div>
    </div>
  )
}

function IconButton({ label, children, pressed, ...props }: { label: string; children: ReactNode; pressed?: boolean; disabled?: boolean; onClick: () => void }) {
  return (
    <Button variant="ghost" className="w-9 px-0!" aria-label={label} title={label} aria-pressed={pressed} {...props}>
      {children}
    </Button>
  )
}
