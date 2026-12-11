// Tải dữ liệu cho một khối trên trang, giữ ba trạng thái: đang tải (data null), lỗi (error), có dữ liệu.
// key là tên dữ liệu trong cache.ts: đã có bản tải trước (mở lại trang, hay prefetch đã tải sẵn) thì vẽ bản đó ngay rồi
// hỏi lại máy chủ ngầm; key đổi (đổi model) thì đổi luôn sang bản của key mới ngay trong lần vẽ đó.
// every > 0 thì hỏi lại máy chủ sau mỗi chừng ấy mili giây, dùng cho hàng chờ và việc đang chạy.
import { useCallback, useEffect, useRef, useState } from 'react'
import { keep, peek } from './cache'

export function useLoad<T>(key: string, fetcher: () => Promise<T>, every = 0) {
  const [state, setState] = useState<{ key: string; data: T | null }>(() => ({ key, data: peek<T>(key) ?? null }))
  const [error, setError] = useState<string | null>(null)
  if (state.key !== key) setState({ key, data: peek<T>(key) ?? null })
  const latest = useRef({ key, fetcher })
  useEffect(() => {
    latest.current = { key, fetcher }
  })

  const reload = useCallback(() => {
    const { key: asked, fetcher: load } = latest.current
    return load().then(
      (value) => {
        keep(asked, value)
        // kết quả về muộn của key cũ (đã bấm sang model khác) thì chỉ cất vào cache, không vẽ
        if (latest.current.key !== asked) return
        setState({ key: asked, data: value })
        setError(null)
      },
      (problem: Error) => {
        if (latest.current.key === asked) setError(problem.message)
      },
    )
  }, [])

  useEffect(() => {
    latest.current = { key, fetcher }
    reload()
    if (!every) return
    const timer = setInterval(reload, every)
    return () => clearInterval(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, every])

  return { data: state.key === key ? state.data : peek<T>(key) ?? null, error, reload }
}
