import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes, useParams } from 'react-router-dom'
import { Toaster } from 'sonner'
import { AuthGate } from './components/AuthGate'
import { Layout } from './components/Layout'
import './index.css'
import { ChecksPage, DatasetsPage } from './pages/Datasets'
import { ExperimentsPage } from './pages/Experiments'
import { FilesPage } from './pages/Files'
import { LabelEditorPage, LabelsPage } from './pages/Labels'
import { ModelsPage } from './pages/Models'
import { PlaygroundPage } from './pages/Playground'
import { JobDetailPage, QueuePage } from './pages/Queue'
import { RunsPage } from './pages/Runs'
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

// đường dẫn của các bản giao diện trước vẫn mở được
function OldJob() {
  const { id } = useParams()
  return <Navigate to={`/queue/${id}`} replace />
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthGate>
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Navigate to="/models" replace />} />
          <Route path="try" element={<PlaygroundPage />} />
          <Route path="files" element={<FilesPage />} />
          <Route path="datasets" element={<DatasetsPage />} />
          <Route path="labels" element={<LabelsPage />} />
          <Route path="labels/edit" element={<LabelEditorPage />} />
          <Route path="experiments" element={<ExperimentsPage />} />
          <Route path="models" element={<ModelsPage />} />
          <Route path="queue" element={<QueuePage />} />
          <Route path="queue/:id" element={<JobDetailPage />} />
          <Route path="checks" element={<ChecksPage />} />
          <Route path="runs" element={<RunsPage />} />
          <Route path="playground" element={<Navigate to="/try" replace />} />
          <Route path="train" element={<Navigate to="/experiments" replace />} />
          <Route path="scores" element={<Navigate to="/models" replace />} />
          <Route path="data" element={<Navigate to="/datasets" replace />} />
          <Route path="jobs" element={<Navigate to="/queue" replace />} />
          <Route path="jobs/:id" element={<OldJob />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
    </AuthGate>
    <ThemedToaster />
  </StrictMode>,
)
