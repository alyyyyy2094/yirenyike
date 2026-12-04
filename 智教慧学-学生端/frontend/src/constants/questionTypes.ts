/** 题型码 → 中文标签的唯一映射；题库、试卷、记录和状态抽屉共用。 */
export const QUESTION_TYPE_LABELS: Record<string, string> = {
  single_choice: '单选',
  choice: '单选',
  multiple_choice: '多选',
  true_false: '判断',
  T_or_F: '判断',
  fill_blank: '填空',
  Fill_blanks: '填空',
  Q_A: '简答',
  operation: '操作',
  unknown: '未知',
}

export const QUESTION_TYPE_OPTIONS = [
  'single_choice',
  'multiple_choice',
  'true_false',
  'fill_blank',
  'Q_A',
] as const

export function questionTypeLabel(type?: string | null): string {
  if (!type) return ''
  return QUESTION_TYPE_LABELS[type] ?? type
}
