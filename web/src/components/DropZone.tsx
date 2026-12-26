// Ô thả tệp lớn ở màn chưa có tệp (Figma: Drop zone) và lớp phủ khi kéo tệp vào bất cứ đâu của trang.
import { Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { cx, Spinner } from './ui'

export const ACCEPT = '.pdf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff'

export function DropZone({ title, sub, busy, onFiles, className, single }: { title: string; sub: string; busy?: boolean; onFiles: (files: File[]) => void; className?: string; single?: boolean }) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  return (
    <button type="button" disabled={busy} onClick={() => input.current?.click()}
      onDragOver={(event) => { event.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
      onDrop={(event) => { event.preventDefault(); event.stopPropagation(); setOver(false); onFiles([...event.dataTransfer.files]) }}
      className={cx('flex w-full flex-col items-center justify-center gap-1.5 rounded-2xl border border-dashed bg-background px-6 text-center transition-colors duration-(--dur-micro) focus-visible:outline-2 focus-visible:outline-primary',
        over ? 'border-primary' : 'border-input hover:border-muted-foreground', className)}>
      <input ref={input} type="file" multiple={!single} accept={ACCEPT} hidden onChange={(event) => { onFiles([...(event.target.files ?? [])]); event.target.value = '' }} />
      {busy ? <Spinner className="size-6" /> : <Upload className="size-6" strokeWidth={1.75} aria-hidden />}
      <span className="text-base font-semibold">{busy ? 'Đang tải lên' : title}</span>
      <span className="text-[13px] text-muted-foreground">{sub}</span>
    </button>
  )
}

// Kéo tệp vào cửa sổ thì hiện lớp phủ. Trong lúc kéo, trình duyệt chỉ cho biết số tệp chứ chưa cho biết tên.
export function DropAnywhere({ onFiles }: { onFiles: (files: File[]) => void }) {
  const [count, setCount] = useState(0)
  const send = useRef(onFiles)
  useEffect(() => { send.current = onFiles })
  useEffect(() => {
    let depth = 0
    const has = (event: DragEvent) => !!event.dataTransfer?.types.includes('Files')
    const enter = (event: DragEvent) => { if (has(event)) { depth += 1; setCount(event.dataTransfer!.items.length || 1) } }
    const leave = (event: DragEvent) => { if (has(event)) { depth -= 1; if (depth <= 0) { depth = 0; setCount(0) } } }
    const over = (event: DragEvent) => { if (has(event)) event.preventDefault() }
    const drop = (event: DragEvent) => {
      depth = 0
      setCount(0)
      if (!has(event) || event.defaultPrevented) return
      event.preventDefault()
      send.current([...event.dataTransfer!.files])
    }
    const list: [string, (event: DragEvent) => void][] = [['dragenter', enter], ['dragleave', leave], ['dragover', over], ['drop', drop]]
    list.forEach(([name, handler]) => window.addEventListener(name, handler as EventListener))
    return () => list.forEach(([name, handler]) => window.removeEventListener(name, handler as EventListener))
  }, [])
  if (!count) return null
  return createPortal(
    <div className="pointer-events-none fixed inset-3 top-[calc(var(--topbar)+12px)] z-(--z-toast) flex flex-col items-center justify-center gap-2.5 rounded-2xl border-2 border-dashed border-primary bg-background/95">
      <Upload className="size-6" aria-hidden />
      <p className="text-[28px] font-semibold">Thả {count} tệp để tải lên</p>
      <p className="text-[15px] text-muted-foreground">PDF, ảnh chụp hay ảnh quét</p>
    </div>, document.body)
}
