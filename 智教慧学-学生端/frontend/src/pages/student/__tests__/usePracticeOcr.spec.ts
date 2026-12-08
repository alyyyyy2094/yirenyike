import { effectScope, ref } from 'vue'
import { beforeEach, expect, it, vi } from 'vitest'
import { ocrImageToText } from '@/api/ocr'
import { usePracticeOcr } from '../usePracticeOcr'

vi.mock('@/api/ocr', () => ({ ocrImageToText: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: { success: vi.fn() } }))

beforeEach(() => vi.mocked(ocrImageToText).mockReset())

function pickImage(): Event {
  const image = new File(['image'], 'answer.png', { type: 'image/png' })
  return { target: { files: [image], value: 'answer.png' } } as unknown as Event
}

it('切题后立即允许识别新图片，并忽略上一题晚到的文本', async () => {
  const scope = effectScope()
  const answer = ref('')
  const questionId = ref<number | undefined>(1)
  let finishOld!: (text: string) => void
  vi.mocked(ocrImageToText)
    .mockReturnValueOnce(new Promise(resolve => { finishOld = resolve }))
    .mockResolvedValueOnce('第二题手写答案')
  const ocr = scope.run(() => usePracticeOcr(answer, () => questionId.value))!

  try {
    const oldRequest = ocr.onOcrPick(pickImage())
    expect(ocr.ocrRunning.value).toBe(true)

    questionId.value = 2
    answer.value = '第二题手输答案'
    await ocr.onOcrPick(pickImage())
    finishOld('第一题迟到的手写答案')
    await oldRequest

    expect(answer.value).toBe('第二题手输答案\n第二题手写答案')
    expect(ocr.ocrRunning.value).toBe(false)
  } finally {
    scope.stop()
  }
})

it('答案进入提交状态时清除识别提示，丢弃晚到的识别错误', async () => {
  const scope = effectScope()
  const answer = ref('准备提交的答案')
  const questionId = ref<number | undefined>(1)
  let rejectOcr!: (error: Error) => void
  vi.mocked(ocrImageToText)
    .mockReturnValueOnce(new Promise((_, reject) => { rejectOcr = reject }))
  const ocr = scope.run(() => usePracticeOcr(answer, () => questionId.value))!

  try {
    const request = ocr.onOcrPick(pickImage())
    questionId.value = undefined
    rejectOcr(new Error('上一请求超时'))
    await request

    expect(ocr.ocrRunning.value).toBe(false)
    expect(ocr.ocrError.value).toBe('')
    expect(answer.value).toBe('准备提交的答案')
  } finally {
    scope.stop()
  }
})
