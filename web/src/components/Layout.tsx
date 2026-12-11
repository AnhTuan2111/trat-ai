// Khung trang theo component "Top bar" và "Nav link" trong Figma (issue #37): thanh trên màu đen cao 52, con dấu và chữ
// Trát, bốn mục Chạy thử, Model, API key, Docs (mục đang mở chữ trắng, gạch đỏ ở dưới), bên phải là tên tài khoản và nút
// đăng xuất. Mỗi trang tự bày phần dưới thanh.
import { LogOut } from 'lucide-react'
import { useEffect } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { prefetch } from '../cache'
import { useAuth } from './AuthGate'
import { AskHost, TooltipHost } from './Overlay'
import { TratMark } from './TratMark'
import { cx, IconButton } from './ui'
import { useSlidePill } from './useSlidePill'

const items = [
  { to: '/try', label: 'Chạy thử' },
  { to: '/models', label: 'Model' },
  { to: '/keys', label: 'API key' },
  { to: '/docs', label: 'Docs' },
]

function TopBar() {
  const auth = useAuth()
  const { pathname } = useLocation()
  // gạch đỏ dưới mục đang mở trượt sang mục mới khi đổi trang
  const { box, pill } = useSlidePill<HTMLElement>('a[aria-current="page"]', pathname, { underline: true })
  return (
    <header className="sticky top-0 z-(--z-sticky-nav) flex h-(--topbar) items-center gap-2 bg-inverse pr-2.5 pl-4">
      <Link to="/" className="flex shrink-0 items-center gap-2.5 rounded-lg text-inverse-foreground focus-visible:outline-2 focus-visible:outline-primary">
        <TratMark className="size-7" />
        <span className="text-base font-semibold">Trát</span>
      </Link>
      <nav ref={box} aria-label="Menu chính" className="relative ml-5 flex h-full min-w-0 overflow-x-auto">
        <span {...pill} className="slide-pill bg-primary" />
        {items.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            className={({ isActive }) => cx(
              'relative flex h-full shrink-0 items-center px-3 text-sm font-medium whitespace-nowrap transition-colors duration-(--dur-short)',
              'focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary',
              isActive ? 'text-inverse-foreground' : 'text-inverse-muted hover:text-inverse-foreground',
            )}
          >
            {item.label}
          </NavLink>
        ))}
      </nav>
      <span className="flex-1" />
      {auth?.me.required && (
        <>
          <span className="text-[13px] text-inverse-muted max-sm:hidden">{auth.me.user}</span>
          <IconButton label="Đăng xuất" tone="dark" onClick={auth.logout}>
            <LogOut className="size-4" aria-hidden />
          </IconButton>
        </>
      )}
    </header>
  )
}

export function Layout() {
  const { pathname } = useLocation()
  // Layout chỉ dựng sau khi đăng nhập xong, nên tải sẵn dữ liệu của các trang ở đây
  useEffect(() => {
    prefetch()
  }, [])
  return (
    <div className="flex min-h-screen flex-col">
      <TopBar />
      <main key={pathname.split('/')[1]} className="page-enter flex min-w-0 flex-1 flex-col">
        <Outlet />
      </main>
      <TooltipHost />
      <AskHost />
    </div>
  )
}
