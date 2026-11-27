// Tải dữ liệu cho một khối trên trang, giữ ba trạng thái: đang tải (data null), lỗi (error), có dữ liệu.
// every > 0 thì hỏi lại máy chủ sau mỗi chừng ấy mili giây, dùng cho hàng chờ và việc đang chạy.
import { useCallback, useEffect, useRef, useState } from 'react'

export function useLoad<T>(fetcher: () => Promise<T>, deps: unknown[] = [], every = 0) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const latest = useRef(fetcher)
  latest.current = fetcher

  const reload = useCallback(
    () =>
      latest.current().then(
        (value) => {
          setData(value)
          setError(null)
        },
        (problem: Error) => setError(problem.message),
      ),
    [],
  )

  useEffect(() => {
    reload()
    if (!every) return
    const timer = setInterval(reload, every)
    return () => clearInterval(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  return { data, error, reload }
}
