// Khung trang theo component "Top bar" và "Nav link" trong Figma (issue #37): thanh trên cao 52, con dấu và chữ Trát vẽ
// từ nét phông bút lông (TratWordmark, dấu sắc nâng lên cho khỏi chìm vào nét ngang chữ T), bốn mục Chạy thử, Model,
// API key, Docs (mục đang mở chữ đậm màu, gạch đỏ ở dưới), bên phải là tên tài khoản và nút đăng xuất. Mỗi trang tự bày
// phần dưới thanh.
import { LogOut } from 'lucide-react'
import { useEffect } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { prefetch } from '../cache'
import { useAuth } from './AuthGate'
import { AskHost, TooltipHost } from './Overlay'
import { TratMark } from './TratMark'
import { TratWordmark } from './TratWordmark'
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
  // gạch đỏ dưới mục đang mở, kèm vệt đỏ mờ dần lên trên, trượt sang mục mới khi đổi trang; các mục rộng bằng nhau,
  // bằng mục có chữ dài nhất (lưới cột 1fr, issue #45)
  const { box, pill } = useSlidePill<HTMLElement>('a[aria-current="page"]', pathname)
  return (
    <header className="sticky top-0 z-(--z-sticky-nav) flex h-(--topbar) items-center gap-2 border-b border-bar-border bg-bar pr-2.5 pl-4 max-sm:gap-1 max-sm:pr-1 max-sm:pl-2">
      <Link to="/" className="flex shrink-0 items-center gap-2.5 rounded-lg text-bar-foreground focus-visible:outline-2 focus-visible:outline-primary">
        <TratMark className="size-7" />
        <TratWordmark className="text-[32px] max-sm:text-[22px]" />
      </Link>
      <nav ref={box} aria-label="Menu chính" className="relative ml-5 grid h-full min-w-0 auto-cols-fr grid-flow-col overflow-x-auto max-sm:ml-1 max-sm:auto-cols-max">
        <span {...pill} className="slide-pill tab-glow" />
        {items.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            className={({ isActive }) => cx(
              'relative flex h-full items-center justify-center px-4 max-sm:px-2 text-sm max-sm:text-[13px] font-medium whitespace-nowrap transition-colors duration-(--dur-short)',
              'focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary',
              isActive ? 'text-bar-foreground' : 'text-bar-muted hover:text-bar-foreground',
            )}
          >
            {item.label}
          </NavLink>
        ))}
      </nav>
      <span className="flex-1" />
      {auth?.me.required && (
        <>
          <span className="text-[13px] text-bar-muted max-sm:hidden">{auth.me.user}</span>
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
    // overflow-y-clip: lúc trang mới hiện lên, nội dung dịch xuống 6px (page-enter); cắt phần thừa đó để trang vừa màn
    // không bị cuộn được 6px
    <div className="flex min-h-screen flex-col overflow-y-clip">
      <TopBar />
      <main key={pathname.split('/')[1]} className="page-enter flex min-w-0 flex-1 flex-col">
        <Outlet />
      </main>
      <TooltipHost />
      <AskHost />
    </div>
  )
}
