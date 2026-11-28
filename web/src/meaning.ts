// Tên và màu của từng split, tên dễ đọc cho các bộ hay gặp, vài hàm so điểm dùng chung.
import type { LabelSet, Recognizer, SetRole } from './api'
import type { Tone } from './components/ui'

// title: chữ hiện khi rê chuột lên chip, thay cho dòng giải thích dài trên trang
export const ROLES: Record<SetRole, { name: string; tone: Tone; title: string }> = {
  draft: { name: 'Nháp', tone: 'person', title: 'Chữ do model tự đọc, chưa ai kiểm tra' },
  train: { name: 'Train', tone: 'plain', title: 'Model học trên dataset này' },
  val: { name: 'Val', tone: 'plain', title: 'Dùng để chọn checkpoint tốt nhất trong lúc train' },
  test: { name: 'Test', tone: 'bad', title: 'Không bao giờ dùng để train, chỉ để chấm điểm' },
  other: { name: 'Chưa rõ', tone: 'plain', title: 'Chưa gán split' },
}

export const SPLITS: SetRole[] = ['train', 'val', 'test', 'other']

const SET_INFO: Record<string, string> = {
  real_test: 'PDF thật',
  real_test_scan: 'PDF thật, giả lập scan',
  syn_test: 'Tự sinh',
  sample: 'Trang mẫu',
  web_test: 'Tự sinh',
  real_train: 'PDF thật',
  real_val: 'PDF thật',
  mix_train: 'PDF thật và tự sinh',
  mix_val: 'PDF thật và tự sinh',
  train: 'Tự sinh',
  val: 'Tự sinh',
}

export function setInfo(set: Pick<LabelSet, 'name' | 'group'>) {
  return SET_INFO[set.name] ?? set.group
}

// thứ tự cột trong bảng điểm: bộ hay dùng đứng trước
export const TEST_ORDER = ['real_test', 'real_test_scan', 'syn_test', 'sample']

export function modelName(model: Pick<Recognizer, 'id' | 'name'>) {
  return model.id === 'base' ? 'base' : model.name
}

// model đã học trên bộ này chưa: điểm chấm trên bộ đã học là điểm giả
export function hasSeen(model: Recognizer, key: string) {
  return model.trained_on?.keys.includes(key) ?? false
}

export function cerValue(text: string | undefined) {
  return text ? parseFloat(text) : NaN
}

export const shortSet = (id: string) => id.split('/').pop()?.replace('.txt', '') ?? id
