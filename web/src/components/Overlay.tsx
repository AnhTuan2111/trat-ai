// Hai thứ trình duyệt tự vẽ mà không đổi được kiểu: tooltip của thuộc tính title và hộp confirm(). Tệp này vẽ lại cả
// hai theo giao diện của Trát, gắn một lần trong Layout.
//
// Tooltip: rê chuột hay focus bằng phím Tab vào phần tử có title thì sau 450 ms hiện một nhãn nhỏ phía trên (hết chỗ thì
// phía dưới). Chữ của title chuyển sang data-tip để trình duyệt không hiện thêm tooltip của nó; phần tử không có
// aria-label thì chữ đó gắn vào aria-description để trình đọc màn hình vẫn đọc được.
//
// Hỏi lại: ask({ title, body, ok, danger }) trả về Promise<boolean>, vẽ bằng thẻ <dialog> nên giữ focus trong hộp,
// Esc là huỷ. Chỉ dùng cho việc không hoàn tác được (xoá tệp, dừng việc đang chạy) và việc gán vào Test.
import { useEffect, useRef, useState } from 'react'
import { Button } from './ui'

const DELAY = 450

export function TooltipHost() {
  const [tip, setTip] = useState<{ text: string; x: number; y: number; below: boolean } | null>(null)

  useEffect(() => {
    let timer = 0
    let current: HTMLElement | null = null

    const take = (el: HTMLElement) => {
      const title = el.getAttribute('title')
      if (title) {
        el.dataset.tip = title
        el.removeAttribute('title')
        if (!el.hasAttribute('aria-label')) el.setAttribute('aria-description', title)
      }
      return el.dataset.tip ?? ''
    }
    const hide = () => {
      clearTimeout(timer)
      current = null
      setTip(null)
    }
    const show = (target: EventTarget | null) => {
      const el = (target as HTMLElement | null)?.closest?.<HTMLElement>('[title], [data-tip]')
      if (!el || el === current) return
      hide()
      const text = take(el)
      if (!text) return
      current = el
      timer = window.setTimeout(() => {
        const box = el.getBoundingClientRect()
        const below = box.top < 48
        setTip({ text, x: Math.min(Math.max(box.left + box.width / 2, 120), window.innerWidth - 120), y: below ? box.bottom + 8 : box.top - 8, below })
      }, DELAY)
    }
    const leave = (event: Event) => {
      const next = (event as PointerEvent).relatedTarget as Node | null
      if (current && (!next || !current.contains(next))) hide()
    }

    document.addEventListener('pointerover', (event) => show(event.target))
    document.addEventListener('pointerout', leave)
    document.addEventListener('focusin', (event) => show(event.target))
    document.addEventListener('focusout', hide)
    document.addEventListener('pointerdown', hide)
    window.addEventListener('scroll', hide, true)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('scroll', hide, true)
    }
  }, [])

  if (!tip) return null
  return (
    <div
      role="tooltip"
      className="tip-in pointer-events-none fixed z-(--z-toast) max-w-72 rounded-md bg-inverse px-2.5 py-1.5 text-xs leading-snug font-medium whitespace-pre-line text-inverse-foreground shadow-e3"
      style={{ left: tip.x, top: tip.y, translate: `-50% ${tip.below ? '0' : '-100%'}` }}
    >
      {tip.text}
    </div>
  )
}

type Ask = { title: string; body?: string; ok: string; danger?: boolean }
let open: ((ask: Ask) => Promise<boolean>) | null = null

export function ask(question: Ask): Promise<boolean> {
  return open ? open(question) : Promise.resolve(window.confirm(question.title))
}

export function AskHost() {
  const dialog = useRef<HTMLDialogElement>(null)
  const [question, setQuestion] = useState<Ask | null>(null)
  const answer = useRef<(value: boolean) => void>(() => undefined)

  useEffect(() => {
    open = (next) => new Promise<boolean>((resolve) => {
      answer.current = resolve
      setQuestion(next)
      requestAnimationFrame(() => dialog.current?.showModal())
    })
    return () => { open = null }
  }, [])

  function close(value: boolean) {
    answer.current(value)
    dialog.current?.close()
  }

  return (
    <dialog
      ref={dialog}
      onCancel={() => answer.current(false)}
      onClose={() => setQuestion(null)}
      className="ask m-auto w-[min(27.5rem,calc(100vw-2rem))] rounded-xl border-0 bg-background p-0 text-foreground shadow-e3"
    >
      {question && (
        <div className="p-6">
          <h2>{question.title}</h2>
          {question.body && <p className="mt-3.5 leading-[22px]">{question.body}</p>}
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="outline" autoFocus onClick={() => close(false)}>Huỷ</Button>
            <Button variant={question.danger ? 'danger' : 'primary'} onClick={() => close(true)}>{question.ok}</Button>
          </div>
        </div>
      )}
    </dialog>
  )
}
