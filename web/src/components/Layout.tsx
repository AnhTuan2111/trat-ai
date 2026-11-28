// Khung trang theo file Figma Trat: thanh bên màu chàm đậm (cả hai theme), con dấu son và chữ Trát ở đầu. Menu chia
// theo cách các công cụ MLOps hay chia: Chạy thử đứng đầu, rồi nhóm Dữ liệu (tệp, dataset, gắn label), nhóm Train
// (experiment, model), cuối cùng là nhóm Hệ thống (hàng chờ, đánh giá). Màn hình hẹp hơn 64rem thì menu thu vào một
// nút ở thanh trên.
import { Box, Database, FlaskConical, FolderOpen, ListTodo, LogOut, Menu, ScanText, Stamp, Tag, X, type LucideIcon } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { api, type Job } from '../api'
import { useAuth } from './AuthGate'
import { AskHost, TooltipHost } from './Overlay'
import { TratMark } from './TratMark'
import { useSlidePill } from './useSlidePill'
import { cx } from './ui'

const groups: { title: string; items: { to: string; label: string; icon: LucideIcon }[] }[] = [
  { title: '', items: [{ to: '/try', label: 'Chạy thử', icon: ScanText }] },
  {
    title: 'Dữ liệu',
    items: [
      { to: '/files', label: 'Tệp', icon: FolderOpen },
      { to: '/datasets', label: 'Dataset', icon: Database },
      { to: '/labels', label: 'Gắn label', icon: Tag },
    ],
  },
  {
    title: 'Train',
    items: [
      { to: '/experiments', label: 'Experiment', icon: FlaskConical },
      { to: '/models', label: 'Model', icon: Box },
    ],
  },
  {
    title: 'Hệ thống',
    items: [
      { to: '/queue', label: 'Hàng chờ', icon: ListTodo },
      { to: '/checks', label: 'Đánh giá', icon: Stamp },
    ],
  },
]

function useActiveJobs() {
  const [jobs, setJobs] = useState<Job[]>([])
  useEffect(() => {
    const load = () => api.jobs().then(setJobs).catch(() => undefined)
    load()
    const timer = setInterval(load, 5000)
    return () => clearInterval(timer)
  }, [])
  return jobs.filter((job) => job.status === 'running' || job.status === 'queued')
}

// Mục đang chọn có nền trượt theo khi đổi trang (.slide-pill), như thanh chọn của iOS
function Nav({ active }: { active: number }) {
  const { pathname, search } = useLocation()
  const { box, pill } = useSlidePill<HTMLElement>('[aria-current="page"]', pathname + search)
  // trang sửa một bộ label nằm dưới /labels, nhưng mở từ Dataset (bộ train, val, test) thì menu sáng mục Dataset
  const fromDatasets = pathname === '/labels/edit' && new URLSearchParams(search).get('from') === 'datasets'
  const current = (to: string) => (fromDatasets ? to === '/datasets' : to === '/labels' ? pathname.startsWith('/labels') : to === '/try' ? pathname.startsWith('/try') || pathname === '/runs' : pathname.startsWith(to))
  const link = ({ isActive }: { isActive: boolean }) =>
    cx(
      'press relative flex items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-sm leading-[18px]',
      'focus-visible:outline-2 focus-visible:outline-son',
      isActive ? 'font-medium text-side-ink' : 'text-side-muted hover:bg-side-active/50 hover:text-side-ink',
    )
  return (
    <nav ref={box} aria-label="Menu chính" className="relative space-y-6">
      <span {...pill} className="slide-pill rounded-lg bg-side-active" aria-hidden />
      {groups.map((group) => (
        <div key={group.title} className="space-y-0.5">
          {group.title && <p className="pb-1 text-xs font-medium text-side-muted">{group.title}</p>}
          <ul className="space-y-0.5">
            {group.items.map((item) => (
              <li key={item.to}>
                <Link to={item.to} className={link({ isActive: current(item.to) })} aria-current={current(item.to) ? 'page' : undefined}>
                  <item.icon className="size-4 shrink-0" aria-hidden />
                  <span className="flex-1 truncate">{item.label}</span>
                  {item.to === '/queue' && active > 0 && (
                    <span className="measured rounded-full bg-son px-1.5 text-xs leading-5 text-on-son">{active}</span>
                  )}
                  <span className={cx('size-1.5 shrink-0 rounded-[1.5px] bg-son transition-[opacity,transform] duration-(--dur-slide) ease-(--ease-ios)', current(item.to) ? 'opacity-100' : 'scale-0 opacity-0')} aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  )
}

function Brand({ size }: { size: 'md' | 'sm' }) {
  return (
    <NavLink
      to="/"
      className="flex items-center gap-2.5 rounded-lg text-side-ink focus-visible:outline-2 focus-visible:outline-son"
    >
      <TratMark className={size === 'md' ? 'size-9' : 'size-8'} />
      <span className="text-[20px] leading-6 font-semibold tracking-[-0.02em]">Trát</span>
    </NavLink>
  )
}

// chỉ hiện khi máy chủ bật đăng nhập; chạy ở máy cá nhân thì không có phiên để thoát
function Logout() {
  const auth = useAuth()
  if (!auth?.me.required) return null
  return (
    <button
      type="button"
      onClick={auth.logout}
      className="press flex h-9 w-full items-center gap-2.5 rounded-lg px-2.5 text-[13px] font-medium text-side-muted hover:bg-side-active hover:text-side-ink focus-visible:outline-2 focus-visible:outline-son"
    >
      <LogOut className="size-4" aria-hidden />
      Đăng xuất {auth.me.user}
    </button>
  )
}

export function Layout() {
  const active = useActiveJobs()
  const [open, setOpen] = useState(false)
  const location = useLocation()
  useEffect(() => setOpen(false), [location.pathname])

  return (
    <div className="min-h-screen lg:flex">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col gap-6 overflow-y-auto bg-side px-3.5 py-[22px] lg:flex">
        <div className="pl-1.5">
          <Brand size="md" />
        </div>
        <Nav active={active.length} />
        <div className="mt-auto">
          <Logout />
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
          <Nav active={active.length} />
          <div className="mt-6">
            <Logout />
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
