// Khung trang, khớp với component "Sidebar" và "Nav item" trong file Figma Trat-AI: thanh bên màu chàm đậm (cả hai
// theme), con dấu son và chữ Trát ở đầu, bốn mục Chạy thử, Model, Benchmark, API key, cuối thanh là tên tài khoản và
// Đăng xuất. Màn hình hẹp hơn 64rem thì menu thu vào một nút ở thanh trên.
import { BarChart3, Box, KeyRound, LogOut, Menu, ScanText, X, type LucideIcon } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from './AuthGate'
import { AskHost, TooltipHost } from './Overlay'
import { TratMark } from './TratMark'
import { useSlidePill } from './useSlidePill'
import { cx } from './ui'

const items: { to: string; label: string; icon: LucideIcon }[] = [
  { to: '/try', label: 'Chạy thử', icon: ScanText },
  { to: '/models', label: 'Model', icon: Box },
  { to: '/benchmark', label: 'Benchmark', icon: BarChart3 },
  { to: '/keys', label: 'API key', icon: KeyRound },
]

// Figma "Nav item": State=Default chữ side-muted, State=Active nền side-active, chữ side-ink và dấu son bên phải.
// Nền mục đang chọn trượt theo khi đổi trang (.slide-pill), như thanh chọn của iOS
function Nav() {
  const { pathname } = useLocation()
  const { box, pill } = useSlidePill<HTMLElement>('[aria-current="page"]', pathname)
  return (
    <nav ref={box} aria-label="Menu chính" className="relative">
      <span {...pill} className="slide-pill rounded-lg bg-side-active" aria-hidden />
      <ul className="space-y-0.5">
        {items.map((item) => {
          const current = pathname.startsWith(item.to)
          return (
            <li key={item.to}>
              <Link
                to={item.to}
                aria-current={current ? 'page' : undefined}
                className={cx(
                  'press relative flex items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-sm leading-[18px]',
                  'focus-visible:outline-2 focus-visible:outline-son',
                  current ? 'font-medium text-side-ink' : 'text-side-muted hover:bg-side-active/50 hover:text-side-ink',
                )}
              >
                <item.icon className="size-4 shrink-0" aria-hidden />
                <span className="flex-1 truncate">{item.label}</span>
                <span className={cx('size-1.5 shrink-0 rounded-[1.5px] bg-son transition-[opacity,transform] duration-(--dur-slide) ease-(--ease-ios)', current ? 'opacity-100' : 'scale-0 opacity-0')} aria-hidden />
              </Link>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}

function Brand({ size }: { size: 'md' | 'sm' }) {
  return (
    <NavLink to="/" className="flex items-center gap-2.5 rounded-lg text-side-ink focus-visible:outline-2 focus-visible:outline-son">
      <TratMark className={size === 'md' ? 'size-9' : 'size-8'} />
      <span className="text-[20px] leading-6 font-semibold tracking-[-0.02em]">Trát</span>
    </NavLink>
  )
}

// Figma "Sidebar", khối Account: tên tài khoản rồi mục Đăng xuất. Chỉ hiện khi máy chủ bật đăng nhập
function Account() {
  const auth = useAuth()
  if (!auth?.me.required) return null
  return (
    <div className="space-y-0.5">
      <p className="px-2.5 text-xs font-medium text-side-muted">{auth.me.user}</p>
      <button
        type="button"
        onClick={auth.logout}
        className="press flex w-full items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-sm leading-[18px] text-side-muted hover:bg-side-active hover:text-side-ink focus-visible:outline-2 focus-visible:outline-son"
      >
        <LogOut className="size-4" aria-hidden />
        Đăng xuất
      </button>
    </div>
  )
}

export function Layout() {
  const [open, setOpen] = useState(false)
  const location = useLocation()
  useEffect(() => setOpen(false), [location.pathname])

  return (
    <div className="min-h-screen lg:flex">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col gap-6 overflow-y-auto bg-side px-3.5 py-[22px] lg:flex">
        <div className="pl-1.5">
          <Brand size="md" />
        </div>
        <Nav />
        <div className="mt-auto">
          <Account />
        </div>
      </aside>

      <header className="top-0 z-(--z-sticky-nav) flex h-14 items-center justify-between bg-side px-4 max-lg:sticky lg:hidden">
        <Brand size="sm" />
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          aria-controls="mobile-menu"
          className="grid size-10 place-items-center rounded-lg text-side-ink hover:bg-side-active focus-visible:outline-2 focus-visible:outline-son"
        >
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
          <span className="visually-hidden">Menu</span>
        </button>
      </header>
      {open && (
        <div id="mobile-menu" className="bg-side px-3.5 pt-2 pb-5 lg:hidden">
          <Nav />
          <div className="mt-6">
            <Account />
          </div>
        </div>
      )}

      <main className="min-w-0 flex-1">
        <div key={location.pathname} className="page-enter mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-7">
          <Outlet />
        </div>
      </main>
      <TooltipHost />
      <AskHost />
    </div>
  )
}
