// Màn nhập và màn kết quả của các model nhận dữ liệu, trừ trò chuyện (Figma: Flow 03, 07, 08, 09, 10, 11). Đầu vào lưu thành một mục ở cột trái nên sửa rồi chạy
// lại được; danh mục, nơi nhận, bảng thời hạn, tiêu chí tìm là phần dùng chung, sửa một lần áp cho mọi mục (server/api_try.py, SHARED).
import { useEffect, useState, type ReactNode } from 'react'
import { api, type ModelId, type Mark, type Trial, type TrialResult } from '../../api'
import { DataForm } from './forms'
import { ClassifyResult, DraftResult, RelatedResult, RetentionResult, RouteResult } from './answers'
import { SearchResult } from './search'
import { Spinner } from '../../components/ui'

export type Bar = (title: string, info: string, ...right: ReactNode[]) => ReactNode

export function DataSetup({ model, id, bar, title, onCancel }: { model: ModelId; id: string | null; bar: Bar; title: string; onCancel?: () => void }) {
  const [start, setStart] = useState<Record<string, unknown> | null>(id ? null : {})
  useEffect(() => { if (id) api.input<Record<string, unknown>>(id).then((x) => setStart(x.data), () => setStart({})) }, [id])
  if (!start) return <>{bar(title, '')}<div className="grid flex-1 place-items-center bg-muted"><Spinner className="size-6" /></div></>
  return <DataForm model={model} fresh={!id} start={start} bar={bar} title={title} onCancel={onCancel} />
}

export type DataView = { trial: Trial; result: TrialResult; mark: (key: string, mark: Mark | null) => void; id: string }

export function DataResult(view: DataView) {
  switch (view.trial.model) {
    case 'trat-classify': return <ClassifyResult {...view} />
    case 'trat-related': return <RelatedResult {...view} />
    case 'trat-route': return <RouteResult {...view} />
    case 'trat-retention': return <RetentionResult {...view} />
    case 'trat-search': return <SearchResult {...view} />
    default: return <DraftResult {...view} />
  }
}
