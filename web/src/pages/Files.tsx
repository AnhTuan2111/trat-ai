// Trang Tệp: thả PDF, ảnh lên máy chủ, xem danh sách, mở chạy thử hay xoá
import { Download, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { api, formatDate, formatSize, type FileItem } from '../api'
import { DropZone } from '../components/DropZone'
import { ask } from '../components/Overlay'
import { Button, buttonClass, Chip, Empty, ErrorNote, PageHeader, Panel, SkeletonRows, Table, Td } from '../components/ui'
import { useLoad } from '../useLoad'

export function FilesPage() {
  const { data: files, error, reload } = useLoad(api.files)

  async function remove(file: FileItem) {
    if (!(await ask({ title: `Xoá tệp ${file.name}?`, body: 'Tệp xoá rồi không lấy lại được. Lịch sử chạy thử của tệp vẫn giữ.', ok: 'Xoá tệp', danger: true }))) return
    try {
      await api.deleteFile(file.id)
      toast.success('Đã xoá tệp')
      reload()
    } catch (problem) {
      toast.error((problem as Error).message)
    }
  }

  return (
    <>
      <PageHeader title="Tệp" action={<label htmlFor="file-input" className={buttonClass('primary', 'cursor-pointer')}>Thêm tệp</label>} />
      <div className="mb-4">
        <DropZone onUploaded={reload} inputId="file-input" />
      </div>
      <Panel>
        {error && !files ? (
          <ErrorNote message={error} onRetry={reload} />
        ) : !files ? (
          <SkeletonRows rows={4} columns={5} />
        ) : files.length === 0 ? (
          <Empty title="Chưa có tệp nào" />
        ) : (
          <Table head={['Tên tệp', 'Loại', 'Số trang', 'Dung lượng', 'Ngày thêm', '']}>
            {files.map((file) => (
              <tr key={file.id} className="hover:bg-paper">
                <Td className="font-medium text-ink">{file.name}</Td>
                <Td>
                  {file.kind === 'image' ? <Chip>Ảnh</Chip> : file.has_text ? <Chip tone="person">PDF có lớp text</Chip> : <Chip>PDF bản scan</Chip>}
                </Td>
                <Td className="measured">{file.pages}</Td>
                <Td className="measured text-xs text-muted">{formatSize(file.size)}</Td>
                <Td className="measured text-xs text-muted">{formatDate(file.created)}</Td>
                <Td>
                  {/* nút xoá đứng tách xa, màu nhạt tới khi rê chuột, để không bấm nhầm khi định tải tệp */}
                  <span className="flex items-center justify-end gap-1">
                    <Link to={`/try?file=${file.id}`} className={buttonClass('outline')}>Chạy thử</Link>
                    <a href={`/api/files/${file.id}/original`} className={buttonClass('ghost', 'w-9 px-0!')} aria-label={`Tải ${file.name}`} title="Tải tệp gốc">
                      <Download className="size-4" aria-hidden />
                    </a>
                    <span className="mx-1 h-5 w-px bg-line" aria-hidden />
                    <Button variant="ghost" className="w-9 px-0! text-muted hover:bg-son-soft hover:text-son" aria-label={`Xoá ${file.name}`} title="Xoá tệp khỏi Trát" onClick={() => remove(file)}>
                      <Trash2 className="size-4" aria-hidden />
                    </Button>
                  </span>
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </>
  )
}
