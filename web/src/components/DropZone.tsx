// Ô thả tệp: kéo PDF, ảnh vào, hoặc bấm để chọn. Tải lên xong thì báo cho trang cha.
// inputId cho nút ở chỗ khác (Thêm tệp trên tiêu đề trang) mở cùng hộp chọn tệp bằng <label htmlFor>.
import { Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, type FileItem } from '../api'
import { cx, Spinner } from './ui'

const ACCEPT = '.pdf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff'

export function DropZone({ onUploaded, compact, inputId }: { onUploaded: (files: FileItem[]) => void; compact?: boolean; inputId?: string }) {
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
        'flex w-full flex-col items-center justify-center gap-2 rounded-card border-[1.5px] border-dashed text-center',
        'transition-colors duration-(--dur-micro) ease-out focus-visible:outline-2 focus-visible:outline-son',
        compact ? 'px-4 py-5' : 'px-4 py-7',
        over ? 'border-son bg-son-soft' : 'border-field bg-surface hover:border-ink-2',
      )}
    >
      <input ref={input} id={inputId} type="file" multiple accept={ACCEPT} hidden onChange={(event) => send(event.target.files)} />
      {busy ? <Spinner className="size-5 text-son" /> : <Upload className="size-5 text-ink-2" aria-hidden />}
      <span className="font-medium text-ink">{busy ? 'Đang tải lên...' : 'Thả PDF hay ảnh vào đây, hoặc bấm để chọn'}</span>
      {!compact && <span className="text-xs text-muted">PDF, PNG, JPG, TIFF</span>}
    </button>
  )
}
