// Trang văn bản ở giữa trang Chạy thử: ảnh trang, các vùng model tìm được tô vàng, thanh nổi sang trang và thu phóng (Figma: Canvas, Page control).
// Rê chuột lên vùng hay lên dòng kết quả thì vùng có viền đỏ và nhãn; active đổi từ bên ngoài thì trang tự cuộn tới vùng ấy.
import { Maximize2, Minimize2 } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { Region } from '../api'
import { Stepper, ZoomButtons } from './kit'
import { cx, IconButton } from './ui'

export type PageSize = { width: number; imageWidth: number; imageHeight: number }

export function Paper({ url, alt, page, pages, onPage, marks = [], quiet, active, onActive, onPick, overlay, edge }: {
  url: string; alt: string; page: number; pages: number; onPage: (page: number) => void
  // quiet: vùng không tô sẵn, chỉ hiện khi rê chuột tới (chữ OCR phủ kín trang nên tô hết thì vàng cả trang)
  marks?: Region[]; quiet?: boolean; active?: string | null; onActive?: (key: string | null) => void; onPick?: (key: string) => void
  // lớp vẽ thêm trên trang: ô ghi số, ngày hay khung đang kéo
  overlay?: (size: PageSize) => ReactNode
  edge?: ReactNode
}) {
  const canvas = useRef<HTMLDivElement>(null)
  const [fit, setFit] = useState(0)
  const [zoom, setZoom] = useState(1)
  const [full, setFull] = useState(false)
  const [image, setImage] = useState<{ url: string; w: number; h: number } | null>(null)
  const [broken, setBroken] = useState<string | null>(null)

  useLayoutEffect(() => {
    const el = canvas.current
    if (!el) return
    const measure = () => setFit(Math.min(el.clientWidth - 48, 900))
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!full) return
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setFull(false) }
    document.addEventListener('keydown', escape)
    return () => document.removeEventListener('keydown', escape)
  }, [full])

  // sang trang thì về đầu trang
  useEffect(() => { canvas.current?.scrollTo({ top: 0 }) }, [page, url])

  useEffect(() => {
    if (!active) return
    const el = canvas.current?.querySelector(`[data-key="${CSS.escape(active)}"]`)
    if (el && !canvas.current?.querySelector('[data-key]:hover')) el.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [active])

  const width = Math.max(fit, 200) * zoom
  const tagged = new Set<string>()
  const ready = image?.url === url
  return (
    <div className={cx('min-h-0 min-w-0 bg-muted', full ? 'fixed inset-0 z-(--z-toast)' : 'relative flex-1 max-lg:h-[70vh] max-lg:flex-none')}>
      <div ref={canvas} className="absolute inset-0 overflow-auto">
        <div className="flex min-h-full min-w-fit justify-center p-6 pb-20">
          <div className="relative shrink-0 self-start bg-white shadow-e2" style={{ width, minHeight: ready ? undefined : width * 1.41 }}>
            {broken === url
              ? <p className="p-10 text-center text-muted-foreground">Không vẽ được trang này.</p>
              : <img src={url} alt={alt} draggable={false} className={cx('block w-full', !ready && 'opacity-0')} onError={() => setBroken(url)}
                onLoad={(event) => setImage({ url, w: event.currentTarget.naturalWidth, h: event.currentTarget.naturalHeight })} />}
            {ready && (
              <>
                <svg aria-hidden className="absolute inset-0 size-full" viewBox="0 0 100 100" preserveAspectRatio="none" style={{ pointerEvents: 'none' }}>
                  {marks.map((mark, i) => mark.poly && (
                    <polygon key={i} data-key={mark.key} className={cx('mark-poly', onPick && 'cursor-pointer')} data-quiet={quiet} data-active={active === mark.key} points={mark.poly.map(([x, y]) => `${x},${y}`).join(' ')}
                      onPointerEnter={() => onActive?.(mark.key)} onPointerLeave={() => onActive?.(null)} onClick={() => onPick?.(mark.key)} />
                  ))}
                </svg>
                {marks.map((mark, i) => {
                  const [x0, y0, x1, y1] = mark.box
                  const on = active === mark.key
                  // một giá trị nằm trên hai dòng thì chỉ vùng đầu có nhãn
                  const tag = on && !tagged.has(mark.key)
                  if (tag) tagged.add(mark.key)
                  return (
                    <div key={i}>
                      {!mark.poly && (
                        <div data-key={mark.key} className={cx('mark', onPick && 'cursor-pointer')} data-quiet={quiet} data-active={on} style={{ left: `${x0}%`, top: `${y0}%`, width: `${x1 - x0}%`, height: `${y1 - y0}%` }}
                          onPointerEnter={() => onActive?.(mark.key)} onPointerLeave={() => onActive?.(null)} onClick={() => onPick?.(mark.key)} />
                      )}
                      {tag && <span className="mark-tag" style={{ left: `${Math.min(x0, 84)}%`, top: `${y0}%`, ...(y0 < 4 ? { translate: '-2px 0', top: `${y1}%`, marginTop: 4 } : {}) }}>{mark.label}</span>}
                    </div>
                  )
                })}
                {overlay?.({ width, imageWidth: image.w, imageHeight: image.h })}
              </>
            )}
          </div>
        </div>
      </div>
      {edge}
      <div className="absolute bottom-5 left-1/2 flex -translate-x-1/2 items-center gap-1 rounded-[10px] bg-background p-1 shadow-e3">
        <Stepper page={page} pages={pages} onChange={onPage} />
        <span className="mx-0.5 h-5 w-px bg-border" />
        <ZoomButtons zoom={zoom} onChange={setZoom} />
        <span className="mx-0.5 h-5 w-px bg-border" />
        <IconButton label={full ? 'Thu lại' : 'Xem cả màn'} onClick={() => setFull(!full)}>{full ? <Minimize2 className="size-4" aria-hidden /> : <Maximize2 className="size-4" aria-hidden />}</IconButton>
      </div>
    </div>
  )
}

// một mảnh cắt từ ảnh trang, phóng to để đối chiếu với giá trị model đọc
export function Crop({ url, box, pad = [1.5, 0.6] }: { url: string; box: [number, number, number, number]; pad?: [number, number] }) {
  const [size, setSize] = useState<{ w: number; h: number } | null>(null)
  const x0 = Math.max(0, box[0] - pad[0]), y0 = Math.max(0, box[1] - pad[1]), x1 = Math.min(100, box[2] + pad[0]), y1 = Math.min(100, box[3] + pad[1])
  const w = x1 - x0, h = y1 - y0
  // mảnh hẹp thì chỉ phóng tới ba lần cỡ thật, khỏi vỡ hình
  const natural = size ? (w / 100) * size.w : 0
  return (
    <div className="relative max-w-full overflow-hidden rounded-lg border border-border bg-white" style={{ width: size ? Math.min(560, natural * 2) : '100%', aspectRatio: size ? `${w * size.w} / ${h * size.h}` : '8 / 1' }}>
      <img src={url} alt="Chỗ model lấy giá trị trên trang" draggable={false} onLoad={(event) => setSize({ w: event.currentTarget.naturalWidth, h: event.currentTarget.naturalHeight })}
        className="absolute max-w-none" style={{ width: `${10000 / w}%`, left: `${(-x0 / w) * 100}%`, top: `${(-y0 / h) * 100}%`, visibility: size ? undefined : 'hidden' }} />
    </div>
  )
}
