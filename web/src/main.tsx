import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Toaster } from 'sonner'
import { AuthGate } from './components/AuthGate'
import { Layout } from './components/Layout'
import './index.css'
import { KeysPage } from './pages/admin/Keys'
import { ModelsPage } from './pages/admin/Models'
import { DocsPage } from './pages/docs/Docs'
import { TryPage } from './pages/try/Try'

// thông báo góc dưới: khối trắng nổi tầng 3, nút Hoàn tác màu đỏ
function AppToaster() {
  return (
    <Toaster
      position="bottom-right"
      toastOptions={{
        unstyled: true,
        classNames: {
          toast: 'flex w-[356px] items-center gap-3 rounded-[10px] bg-background py-3 pr-3 pl-4 text-[13px] font-medium text-foreground shadow-e3',
          content: 'flex-1',
          title: 'flex-1',
          description: 'text-xs font-normal text-muted-foreground',
          actionButton: 'press h-7 shrink-0 rounded-md bg-primary px-2.5 text-xs font-medium text-primary-foreground',
          error: '[&_[data-icon]]:text-primary',
        },
      }}
    />
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthGate>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Navigate to="/try" replace />} />
            <Route path="try" element={<TryPage />} />
            <Route path="try/:model/:item?" element={<TryPage />} />
            <Route path="models" element={<ModelsPage />} />
            <Route path="models/:model" element={<ModelsPage />} />
            <Route path="keys" element={<KeysPage />} />
            <Route path="keys/:key" element={<KeysPage />} />
            <Route path="docs" element={<Navigate to="/docs/connect" replace />} />
            <Route path="docs/:topic" element={<DocsPage />} />
            <Route path="benchmark" element={<Navigate to="/models" replace />} />
            <Route path="*" element={<Navigate to="/try" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AuthGate>
    <AppToaster />
  </StrictMode>,
)
