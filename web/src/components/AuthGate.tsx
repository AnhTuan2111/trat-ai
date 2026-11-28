// Cổng đăng nhập: hỏi /api/auth/me khi mở trang. Máy chủ không bật đăng nhập (chạy ở máy cá nhân) thì vào thẳng; bật
// mà chưa có phiên thì hiện trang đăng nhập. Phiên hết hạn giữa chừng thì request nào cũng nhận 401, api.ts phát sự
// kiện UNAUTHORIZED và cổng quay về trang đăng nhập.
import { LogIn } from 'lucide-react'
import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { api, UNAUTHORIZED, type Me } from '../api'
import { TratMark } from './TratMark'
import { Button, Field, Spinner, ThemeToggle } from './ui'

const AuthContext = createContext<{ me: Me; logout: () => void } | null>(null)

export function useAuth() {
  return useContext(AuthContext)
}

export function AuthGate({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null | 'out'>(null)

  useEffect(() => {
    api.me().then(setMe, () => setMe('out'))
    const out = () => setMe('out')
    window.addEventListener(UNAUTHORIZED, out)
    return () => window.removeEventListener(UNAUTHORIZED, out)
  }, [])

  if (me === null) {
    return (
      <div className="grid min-h-screen place-items-center text-muted">
        <Spinner className="size-5" />
      </div>
    )
  }
  if (me === 'out') return <LoginPage onDone={setMe} />
  const logout = () => api.logout().finally(() => setMe('out'))
  return <AuthContext.Provider value={{ me, logout }}>{children}</AuthContext.Provider>
}

function LoginPage({ onDone }: { onDone: (me: Me) => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const { user } = await api.login(username.trim(), password)
      onDone({ user, required: true })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
      setBusy(false)
    }
  }

  return (
    <div className="page-enter relative grid min-h-screen place-items-center bg-paper px-4">
      <div className="absolute top-5 right-5">
        <ThemeToggle />
      </div>
      <form onSubmit={submit} className="w-full max-w-[360px] rounded-[14px] border border-line bg-surface p-7 shadow-sm">
        <div className="mb-7 flex items-center gap-3">
          <TratMark className="size-10" />
          <h1 className="text-[22px] leading-7 font-semibold tracking-[-0.02em] text-ink">Đăng nhập Trát</h1>
        </div>
        <div className="space-y-4">
          <Field label="Tên đăng nhập">
            <input
              className="input w-full"
              autoComplete="username"
              autoFocus
              required
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
          </Field>
          <Field label="Mật khẩu">
            <input
              className="input w-full"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </Field>
        </div>
        {error && (
          <p role="alert" className="mt-4 text-[13px] font-medium text-son">
            {error}
          </p>
        )}
        <Button variant="primary" type="submit" busy={busy} className="mt-6 w-full">
          {!busy && <LogIn className="size-4" aria-hidden />}
          Đăng nhập
        </Button>
      </form>
    </div>
  )
}
