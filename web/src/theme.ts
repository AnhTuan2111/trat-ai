// Theme sáng, tối: lưu ở localStorage, gắn vào data-theme của thẻ html (tokens.css đọc thuộc tính này).
// index.html gắn sẵn trước khi React chạy để trang không chớp màu khi mở.
import { useEffect, useState } from 'react'
import { flushSync } from 'react-dom'

export type Theme = 'light' | 'dark'
const KEY = 'trat-theme'

export function currentTheme(): Theme {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'
}

const listeners = new Set<(theme: Theme) => void>()

function apply(theme: Theme) {
  document.documentElement.dataset.theme = theme
  localStorage.setItem(KEY, theme)
  listeners.forEach((listener) => listener(theme))
}

// Đổi theme như iPhone đổi chế độ tối: cả trang mờ dần từ màu cũ sang màu mới (View Transitions, CSS ở index.css).
// Trình duyệt chưa có View Transitions thì đổi ngay.
export function setTheme(theme: Theme) {
  const doc = document as Document & { startViewTransition?: (update: () => void) => unknown }
  if (doc.startViewTransition) doc.startViewTransition(() => flushSync(() => apply(theme)))
  else apply(theme)
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, set] = useState<Theme>(currentTheme)
  useEffect(() => {
    listeners.add(set)
    return () => void listeners.delete(set)
  }, [])
  return [theme, setTheme]
}
