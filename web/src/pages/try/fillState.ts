// Trạng thái của phần ghi số, ngày ở trang Chạy thử (issue #52), tách khỏi fill.tsx để tệp đó chỉ có component.
import { useEffect, useRef } from 'react'
import { toast } from 'sonner'
import { api, type Box, type FillInfo, type FillSlot, type FillValues, type SlotKey } from '../../api'

export type DateParts = { day: number | null; month: number | null; year: number | null }

export type FillState = {
  number: string
  symbol: string
  place: string
  date: DateParts
  // ngày vừa bị xoá vì tháng, năm mới không có ngày đó
  dayCleared: number | null
  boxes: Partial<Record<SlotKey, Box>>
  // nhóm đã có chữ trên văn bản mà người dùng bấm Đổi
  editNumber: boolean
  editDate: boolean
  info: FillInfo
  written: { url: string; signed: boolean } | null
  busy: boolean
}

const digits = (text: string | undefined) => {
  const m = (text ?? '').match(/\d+/)
  return m ? Number(m[0]) : null
}

// ngày, tháng, năm đang in trên văn bản, để hiện trong ô bị khoá
export function printedDate(info: FillInfo): DateParts {
  const s = info.date.slots
  const year = s.YEAR?.filled ? digits(s.YEAR.current) : null
  return { day: s.DAY?.filled ? digits(s.DAY.current) : null, month: s.MONTH?.filled ? digits(s.MONTH.current) : null, year }
}

export function startFill(info: FillInfo): FillState {
  const printed = printedDate(info)
  return {
    number: '', symbol: info.number.slots.SYMBOL?.prefix ?? '',
    // địa danh in sẵn thì để yên; còn trống (hàng dấu chấm) thì ô Địa danh bắt đầu trống
    place: info.date.slots.PLACE?.filled ? info.date.place ?? '' : '',
    // tháng, năm in sẵn thì ô ấy bắt đầu bằng số đã in, để bảng chọn ngày biết tháng có bao nhiêu ngày
    date: { day: null, month: printed.month, year: printed.year }, dayCleared: null,
    boxes: {}, editNumber: false, editDate: false, info, written: null, busy: false,
  }
}

export const daysIn = (month: number | null, year: number | null) => (month ? new Date(year ?? 2024, month, 0).getDate() : 31)

// ô đã có chữ: khoá tới khi bấm Đổi. Ngày, tháng, năm khoá riêng từng ô, vì văn bản hay in sẵn tháng, năm và chỉ để trống ngày
export const numberLocked = (s: FillState) => !!s.info.number.slots.NUMBER?.filled && !s.editNumber
export const partLocked = (s: FillState, key: 'DAY' | 'MONTH' | 'YEAR') => !!s.info.date.slots[key]?.filled && !s.editDate

// số, ngày, ô đã kéo gửi lên máy chủ; ô đã có chữ mà chưa bấm Đổi thì giữ nguyên trên văn bản
export function fillValues(state: FillState): FillValues {
  const edit: SlotKey[] = []
  if (state.editNumber) edit.push('NUMBER', 'SYMBOL')
  if (state.editDate) edit.push('DAY', 'MONTH', 'YEAR')
  return {
    issueNumber: state.number.trim() || undefined,
    symbol: state.symbol.trim() || undefined,
    place: state.place.trim() || undefined,
    day: state.date.day ?? undefined, month: state.date.month ?? undefined, year: state.date.year ?? undefined,
    boxes: state.boxes, edit,
  }
}

// các chỗ sẽ ghi (có chữ, chưa có hay đã bấm Đổi), theo thứ tự trên trang
export function pendingSlots(state: FillState): [SlotKey, FillSlot][] {
  const values = fillValues(state)
  const out: [SlotKey, FillSlot][] = []
  for (const item of [state.info.number, state.info.date]) {
    for (const [key, slot] of Object.entries(item.slots) as [SlotKey, FillSlot][]) {
      if (slot.text && (!slot.filled || values.edit.includes(key))) out.push([key, slot])
    }
  }
  return out
}

// gọi /api/fill/check sau khi người dùng ngừng gõ, chọn hay thả ô 250 ms, rồi thay info bằng kết quả mới
export function useFillCheck(trialId: string | undefined, state: FillState | null, set: (change: Partial<FillState>) => void) {
  const key = state ? JSON.stringify(fillValues(state)) : ''
  const last = useRef('')
  useEffect(() => {
    if (!trialId || !state || state.written || key === last.current) return
    const timer = setTimeout(() => {
      last.current = key
      api.fillCheck(trialId, JSON.parse(key)).then((info) => set({ info })).catch((error) => toast.error((error as Error).message))
    }, 250)
    return () => clearTimeout(timer)
    // set đổi theo mỗi lần vẽ; chỉ cần gọi lại khi số, ngày hay ô đổi
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trialId, key, state?.written])
}
