// Mảnh dùng ở mọi màn của trang Chạy thử: ô chọn lần chạy, khung kết quả bên phải, các bước đang chạy, request và response.
import { Check, ChevronDown, CircleStop, RotateCcwClock } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Trial, TrialHead } from '../../api'
import { CodeCard, InnerHead, Json } from '../../components/Json'
import { Popover, StepItem } from '../../components/kit'
import { Button, cx } from '../../components/ui'
import { clock, dateText, dump, isToday, msText, secs, when } from '../../lib'

const runTime = (run: TrialHead) => (isToday(run.created) ? `Hôm nay ${clock(run.created)}` : `${dateText(run.created)} ${clock(run.created)}`)
export const runLabel = (run: TrialHead) => `${when(run.created)}${run.version ? `, ${run.version}` : ''}`
export const runName = (run: TrialHead) => `${runTime(run)}${run.version ? `, ${run.version}` : ''}`

export function RunSelect({ runs, current, onPick, onCompare }: { runs: TrialHead[]; current: TrialHead; onPick: (id: string) => void; onCompare?: () => void }) {
  return (
    <Popover label="Các lần đã chạy" width={360} align="right" className="p-2" trigger={(open, toggle) => (
      <button type="button" aria-haspopup="listbox" aria-expanded={open} title="Các lần đã chạy" onClick={toggle}
        className={cx('press inline-flex h-8 items-center gap-2 rounded-lg border border-input px-2.5 text-[13px] font-medium whitespace-nowrap hover:bg-muted focus-visible:outline-2 focus-visible:outline-primary', open ? 'bg-muted' : 'bg-background')}>
        <RotateCcwClock className="size-4" aria-hidden />{runLabel(current)}<ChevronDown className="size-4 text-muted-foreground" aria-hidden />
      </button>
    )}>
      {(close) => (
        <>
          <div role="listbox" aria-label="Các lần đã chạy">
            {runs.map((run) => (
              <button key={run.id} type="button" role="option" aria-selected={run.id === current.id} onClick={() => { onPick(run.id); close() }}
                className="flex w-full items-center gap-2.5 rounded-lg px-3 py-[9px] text-left text-[13px] hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary">
                <span className="w-4">{run.id === current.id && <Check className="size-4 text-primary" aria-hidden />}</span>
                <span className={cx('flex-1', run.id === current.id && 'font-semibold')}>{runTime(run)}</span>
                <span className="measured font-medium">{run.version}</span>
                <span className={cx('w-24 text-right', run.status === 'error' ? 'font-medium text-primary' : 'text-muted-foreground')}>
                  {run.status === 'ok' ? msText(run.ms) : run.status === 'running' ? 'đang chạy' : run.status === 'stopped' ? 'đã dừng' : 'lỗi'}
                </span>
              </button>
            ))}
          </div>
          {onCompare && <div className="px-1.5 pt-2.5 pb-1"><Button size="sm" onClick={() => { close(); onCompare() }}>So với lần khác</Button></div>}
        </>
      )}
    </Popover>
  )
}

// khung kết quả bên phải trang giấy
export function Pane({ title, facts = [], children, foot }: { title: ReactNode; facts?: (string | null | false | undefined)[]; children: ReactNode; foot?: ReactNode }) {
  return (
    <section aria-label="Kết quả" className="flex w-[52%] max-w-[620px] min-w-[400px] shrink-0 flex-col border-l border-border bg-background max-lg:w-full max-lg:max-w-none max-lg:min-w-0 max-lg:border-t max-lg:border-l-0">
      <header className="flex shrink-0 items-center gap-4 border-b border-border px-5 py-4">
        <h2 className="flex-1 text-xl">{title}</h2>
        {facts.filter(Boolean).map((fact, i) => <span key={i} className="text-[13px] whitespace-nowrap text-muted-foreground">{fact}</span>)}
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
      {foot}
    </section>
  )
}

export function Steps({ trial, estimate }: { trial: Trial; estimate?: string }) {
  const progress = trial.progress
  return (
    <div className="px-5 py-3.5" role="status">
      {progress?.steps.map((step, i) => <StepItem key={i} state="done" name={step.name} time={secs(step.seconds)} />)}
      {progress?.now && <StepItem state="running" name={progress.now.name} time={`${Math.round(progress.now.seconds)} giây`} />}
      {!progress?.now && !progress?.steps.length && <StepItem state="waiting" name="Đang chờ tới lượt" />}
      {progress?.stopping
        ? <p className="mt-1 pl-8 text-[13px] text-muted-foreground">Trát sẽ dừng khi xong bước này.</p>
        : estimate && <p className="mt-1 pl-8 text-[13px] text-muted-foreground">{estimate}</p>}
    </div>
  )
}

export function Failed({ trial, onRetry }: { trial: Trial; onRetry: () => void }) {
  const stopped = trial.status === 'stopped'
  return (
    <div role="alert" className="flex h-full flex-col items-center justify-center gap-2 px-8 py-16 text-center">
      {stopped && <CircleStop className="mb-1 size-6" strokeWidth={1.75} aria-hidden />}
      <p className="text-xl font-semibold">{stopped ? 'Lần chạy này đã dừng' : 'Chạy không xong'}</p>
      <p className="max-w-[44ch] text-muted-foreground">{stopped ? 'Chưa có kết quả nào kịp xong trước khi dừng.' : trial.error}</p>
      <Button className="mt-3" onClick={onRetry}>Chạy lại</Button>
    </div>
  )
}

export function RequestResponse({ trial }: { trial: Trial }) {
  const result = trial.result!
  const output = result.output
  const full = { ...result.request, ...(result.data ? { du_lieu: result.data } : {}) }
  return (
    <div className="grid min-h-0 flex-1 gap-5 bg-muted p-6 max-lg:auto-rows-[70vh] lg:grid-cols-2 lg:grid-rows-[minmax(0,1fr)]">
      <CodeCard title="Request" meta="POST /v1/chat/completions" copy={dump(full)}>
        <Json value={result.request} className="px-5 py-4" />
        {result.data && Object.keys(result.data).length > 0 && (
          <>
            <InnerHead>Giữa hai thẻ &lt;du_lieu&gt;</InnerHead>
            <Json value={result.data} className="px-5 py-4" />
          </>
        )}
      </CodeCard>
      <CodeCard title="Response" meta={trial.model === 'trat-chat' ? `200, ${msText(trial.ms)}` : `200, ${msText(trial.ms)}, choices[0].message.content`} copy={dump(output)}>
        <Json value={output} className="px-5 py-4" />
      </CodeCard>
    </div>
  )
}

// nền xám có cột nội dung, cho các màn không có trang giấy
export function Ground({ children, className, narrow }: { children: ReactNode; className?: string; narrow?: boolean }) {
  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-muted">
      <div className={cx('mx-auto space-y-5 px-8 py-7 pb-16 max-lg:px-4', narrow ? 'max-w-[1112px]' : 'max-w-[1240px]', className)}>{children}</div>
    </div>
  )
}
