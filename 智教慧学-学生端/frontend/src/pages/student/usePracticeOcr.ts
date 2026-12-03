import { ref, type Ref } from 'vue'
import { ElMessage } from 'element-plus'
import { ocrImageToText } from '@/api/ocr'

/**
 * 简答题手写作答拍照/相册选图。
 *
 * 识别结果只追加到答题框，由学生确认后提交；不自动判分或落库。
 */
export function usePracticeOcr(userAnswer: Ref<string>) {
  const ocrFileInput = ref<HTMLInputElement | null>(null)
  const ocrRunning = ref(false)
  const ocrError = ref('')

  function triggerOcrPick() {
    ocrFileInput.value?.click()
  }

  async function onOcrPick(event: Event) {
    const input = event.target as HTMLInputElement
    const file = input.files?.[0]
    input.value = ''
    if (!file || ocrRunning.value) return
    ocrRunning.value = true
    ocrError.value = ''
    try {
      const text = await ocrImageToText(file)
      if (!text) {
        ocrError.value = '没有识别出文字，试试光线充足的照片'
        return
      }
      userAnswer.value = userAnswer.value ? `${userAnswer.value}\n${text}` : text
      ElMessage.success('识别完成，已填入答题区（可手动修改）')
    } catch (err: any) {
      ocrError.value = err?.message || 'OCR 识别失败'
    } finally {
      ocrRunning.value = false
    }
  }

  return { ocrFileInput, ocrRunning, ocrError, triggerOcrPick, onOcrPick }
}
