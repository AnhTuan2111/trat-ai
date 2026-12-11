// Thanh chọn trượt như iOS (issue #44): mục đang chọn trong menu trên, Tabs, nhóm chip, mục lục Docs, danh sách tệp không
// đổi nền tức thì mà một lớp nền trượt từ mục cũ sang mục mới.
// Lớp nền (.slide-pill) phủ cả khung, clip-path cắt chỉ chừa ô của mục đang chọn; trượt là chạy clip-path, nên không phải
// animate width, height làm trình duyệt tính lại bố cục mỗi khung hình. underline thì chỉ chừa 2px ở đáy mục (gạch đỏ).
// Lần đo đầu chưa bật transition (data-ready="false") nên trang mở ra không thấy nền trượt từ góc vào. ResizeObserver đo
// lại khi khung hay mục đổi cỡ (chữ tải xong, cửa sổ hẹp lại).
import { useLayoutEffect, useRef, useState, type CSSProperties } from 'react'

export function useSlidePill<T extends HTMLElement>(selector: string, key: string, { radius = 0, underline = false } = {}) {
  const box = useRef<T>(null)
  const [style, setStyle] = useState<CSSProperties>({ opacity: 0 })
  const [ready, setReady] = useState(false)

  useLayoutEffect(() => {
    const root = box.current
    if (!root) return
    const measure = () => {
      const active = root.querySelector<HTMLElement>(selector)
      if (!active) return setStyle((old) => ({ ...old, opacity: 0 }))
      const outer = root.getBoundingClientRect()
      const inner = active.getBoundingClientRect()
      // toạ độ trong vùng cuộn của khung, nên khung có thanh cuộn (danh sách tệp, menu trên khi màn hẹp) vẫn đặt đúng ô
      const width = root.scrollWidth
      const height = root.scrollHeight
      const x = inner.left - outer.left - root.clientLeft + root.scrollLeft
      let y = inner.top - outer.top - root.clientTop + root.scrollTop
      let h = inner.height
      if (underline) {
        y += h - 2
        h = 2
      }
      // mép phải, mép dưới tính từ 100% của lớp nền: khung đổi cao ngay lúc đang trượt (Docs đổi bài) thì ô vẫn giữ cỡ,
      // không bị kéo dài theo chiều cao cũ
      setStyle({
        width,
        height,
        clipPath: `inset(${y}px calc(100% - ${x + inner.width}px) calc(100% - ${y + h}px) ${x}px round ${radius}px)`,
        opacity: 1,
      })
    }
    measure()
    const frame = requestAnimationFrame(() => setReady(true))
    const observer = new ResizeObserver(measure)
    observer.observe(root)
    const active = root.querySelector<HTMLElement>(selector)
    if (active) observer.observe(active)
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
    }
  }, [selector, key, radius, underline])

  return { box, pill: { style, 'data-ready': String(ready), 'aria-hidden': true } as const }
}
