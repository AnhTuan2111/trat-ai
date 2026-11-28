// Trang Lịch sử chạy: mỗi lần bấm Chạy ở trang Chạy thử, bấm một dòng để mở lại kết quả
import { Link, useNavigate } from 'react-router-dom'
import { api, formatDate, taskName, type Run } from '../api'
import { buttonClass, Empty, ErrorNote, PageHeader, Panel, SkeletonRows, Table, Td } from '../components/ui'
import { useLoad } from '../useLoad'

export function RunTable({ runs }: { runs: Run[] }) {
  const navigate = useNavigate()
  if (!runs.length) {
    return (
      <Empty title="Chưa chạy lần nào" action={<Link to="/try" className={buttonClass()}>Chạy thử</Link>} />
    )
  }
  return (
    <Table head={['Lúc chạy', 'Tệp', 'Tác vụ', 'Model', 'Thời gian', 'Kết quả']}>
      {runs.map((run) => (
        <tr key={run.id} onClick={() => navigate(`/try?run=${run.id}`)} className="cursor-pointer hover:bg-paper">
          <Td className="measured text-xs whitespace-nowrap text-muted">{formatDate(run.created)}</Td>
          <Td>
            <Link to={`/try?run=${run.id}`} onClick={(event) => event.stopPropagation()} className="font-medium text-ink hover:text-son">
              {run.file_name}
            </Link>
            <span className="block text-xs text-muted">trang {run.page + 1}</span>
          </Td>
          <Td className="text-ink-2">{taskName[run.task] ?? run.task}</Td>
          <Td className="measured text-xs text-ink-2">{run.model}</Td>
          <Td className="measured text-xs whitespace-nowrap text-ink-2">{String(run.seconds).replace('.', ',')} giây</Td>
          <Td className="text-ink-2">{run.summary}</Td>
        </tr>
      ))}
    </Table>
  )
}

export function RunsPage() {
  const { data, error, reload } = useLoad(api.runs)
  return (
    <>
      <PageHeader title="Lịch sử chạy thử" />
      <Panel>
        {error && !data ? <ErrorNote message={error} onRetry={reload} /> : !data ? <SkeletonRows rows={6} columns={5} /> : <RunTable runs={data} />}
      </Panel>
    </>
  )
}
