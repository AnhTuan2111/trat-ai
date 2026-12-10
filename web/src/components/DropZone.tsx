// Ô thả tệp ở cuối cột tệp (trang Chạy thử): kéo PDF, ảnh vào hay bấm để chọn. Tải lên xong thì báo cho trang cha.
import { Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, type FileItem } from '../api'
import { cx, Spinner } from './ui'

const ACCEPT = '.pdf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff'

export function DropZone({ onUploaded, large }: { onUploaded: (files: FileItem[]) => void; large?: boolean }) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)

  async function send(list: FileList | null) {
    if (!list?.length) return
    setBusy(true)
    try {
      const saved = await api.upload([...list])
      toast.success(`Đã thêm ${saved.length} tệp`)
      onUploaded(saved)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }

  return (
    <button
      type="button"
      onClick={() => input.current?.click()}
      onDragOver={(event) => {
        event.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault()
        setOver(false)
        send(event.dataTransfer.files)
      }}
      className={cx(
        'flex w-full flex-col items-center justify-center gap-1 rounded-[10px] border border-dashed text-center',
        'transition-colors duration-(--dur-micro) focus-visible:outline-2 focus-visible:outline-primary',
        large ? 'px-6 py-12' : 'px-3.5 py-3.5',
        over ? 'border-primary bg-primary-tint/40' : 'border-input hover:border-muted-foreground',
      )}
    >
      <input ref={input} type="file" multiple accept={ACCEPT} hidden onChange={(event) => send(event.target.files)} />
      {busy ? <Spinner className="size-4 text-primary" /> : <Upload className="size-4 text-muted-foreground" aria-hidden />}
      <span className="text-[13px] font-medium">{busy ? 'Đang tải lên' : 'Thả tệp vào đây'}</span>
      <span className="text-xs text-muted-foreground">hoặc bấm để chọn PDF, ảnh</span>
    </button>
  )
}
