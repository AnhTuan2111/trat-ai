import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Toaster } from 'sonner'
import { AuthGate } from './components/AuthGate'
import { Layout } from './components/Layout'
import './index.css'
import { ApiKeysPage } from './pages/ApiKeys'
import { BenchmarkPage } from './pages/Benchmark'
import { ModelsPage } from './pages/Models'
import { PlaygroundPage } from './pages/Playground'
import { useTheme } from './theme'

// thông báo góc dưới vẽ lại theo component Thông báo trong Figma: nền surface, viền line, nút Hoàn tác màu son
function ThemedToaster() {
  const [theme] = useTheme()
  return (
    <Toaster
      theme={theme}
      position="bottom-right"
      toastOptions={{
        unstyled: true,
        classNames: {
          toast: 'flex w-[356px] items-center gap-3 rounded-[10px] border border-line bg-surface py-3 pr-3 pl-4 text-[13px] font-medium text-ink shadow-sm',
          content: 'flex-1',
          title: 'flex-1',
          description: 'text-xs font-normal text-muted',
          actionButton: 'press h-7 shrink-0 rounded-md bg-son px-2.5 text-xs font-medium text-on-son',
          success: '[&_[data-icon]]:text-ok',
          error: '[&_[data-icon]]:text-son',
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
          <Route path="try" element={<PlaygroundPage />} />
          <Route path="models" element={<ModelsPage />} />
          <Route path="benchmark" element={<BenchmarkPage />} />
          <Route path="keys" element={<ApiKeysPage />} />
          <Route path="*" element={<Navigate to="/try" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
    </AuthGate>
    <ThemedToaster />
  </StrictMode>,
)
