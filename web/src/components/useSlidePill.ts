// Đo vị trí mục đang chọn trong một khung (Tabs, menu bên trái) để nền trượt (.slide-pill) chạy tới đó.
// Lần đo đầu chưa bật transition (data-ready="false") nên trang mở ra không thấy nền trượt từ góc vào.
// ResizeObserver đo lại khi khung đổi cỡ (chữ tải xong, cửa sổ hẹp lại).
import { useLayoutEffect, useRef, useState, type CSSProperties } from 'react'

export function useSlidePill<T extends HTMLElement>(selector: string, key: unknown) {
  const box = useRef<T>(null)
  const [style, setStyle] = useState<CSSProperties>({ opacity: 0 })
  const [ready, setReady] = useState(false)

  useLayoutEffect(() => {
    const root = box.current
    if (!root) return
    const measure = () => {
      const active = root.querySelector<HTMLElement>(selector)
      if (!active) return setStyle({ opacity: 0 })
      const outer = root.getBoundingClientRect()
      const inner = active.getBoundingClientRect()
      setStyle({
        '--pill-x': `${inner.left - outer.left - root.clientLeft}px`,
        '--pill-y': `${inner.top - outer.top - root.clientTop}px`,
        '--pill-w': `${inner.width}px`,
        '--pill-h': `${inner.height}px`,
        opacity: 1,
      } as CSSProperties)
    }
    measure()
    const frame = requestAnimationFrame(() => setReady(true))
    const observer = new ResizeObserver(measure)
    observer.observe(root)
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
    }
  }, [selector, key])

  return { box, pill: { style, 'data-ready': String(ready) } as const }
}
