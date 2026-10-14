import { computed, onMounted, ref } from 'vue'
import request from '@/utils/request'

interface DocumentLimits {
  max_file_mb: number
  max_files: number
  max_total_mb: number
  pdf_batch_pages: number
}

/** 上传前读取服务端策略；获取失败明确提示，不默默套用过期上限。 */
export function useDocumentLimits() {
  const limits = ref<DocumentLimits | null>(null)
  const limitsError = ref('')
  async function loadLimits() {
    limitsError.value = ''
    try {
      limits.value = await request.get<DocumentLimits>('/ocr/limits')
    } catch {
      limitsError.value = '无法读取上传配置，请确认后端已启动后重试'
    }
  }
  onMounted(loadLimits)
  const limitsTip = computed(() => limits.value
    ? `单文件最大 ${limits.value.max_file_mb}MB，单次最多 ${limits.value.max_files} 个文件，总大小最多 ${limits.value.max_total_mb}MB；PDF 每 ${limits.value.pdf_batch_pages} 页自动分批`
    : limitsError.value || '正在读取上传配置…')
  function fileError(file: File, selected: File[] = [], singleRequest = true): string {
    if (!limits.value) return limitsError.value || '正在读取上传配置，请稍后选择文件'
    if (file.size > limits.value.max_file_mb * 1024 * 1024) return `单文件不能超过 ${limits.value.max_file_mb}MB`
    if (singleRequest && selected.length >= limits.value.max_files) return `单次最多上传 ${limits.value.max_files} 个文件`
    if (singleRequest && selected.reduce((sum, f) => sum + f.size, file.size) > limits.value.max_total_mb * 1024 * 1024) return `本次总大小不能超过 ${limits.value.max_total_mb}MB`
    return ''
  }
  return { limits, limitsError, limitsTip, loadLimits, fileError }
}
