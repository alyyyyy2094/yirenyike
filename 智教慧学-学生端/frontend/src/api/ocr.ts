// frontend/src/api/ocr.ts
import JSZip from 'jszip'
import request from '@/utils/request'

export interface OcrParams {
  lang: 'ch' | 'en' | 'japan' | 'korean'
  formula_enable: boolean
  table_enable: boolean
  start_page_id: number
  end_page_id: number
}

export interface TaskSubmitResponse {
  task_id: string
  status: string
  status_url: string
  result_url: string
  file_names?: string[]
  created_at?: string
}

export interface TaskStatusResponse {
  task_id: string
  status: 'pending' | 'processing' | 'completed' | 'failed'
  file_names: string[]
  created_at: string
  started_at?: string
  completed_at?: string
  error?: string
  completed_batches?: number
  total_batches?: number
}

/**
 * 提交 OCR 任务
 */
export async function submitOcrTask(
  files: File[],
  params: OcrParams,
): Promise<TaskSubmitResponse> {
  const formData = new FormData()

  files.forEach((file) => {
    formData.append('files', file)
  })

  formData.append('lang', params.lang)
  formData.append('formula_enable', String(params.formula_enable))
  formData.append('table_enable', String(params.table_enable))
  formData.append('start_page_id', String(params.start_page_id))
  formData.append('end_page_id', String(params.end_page_id))

  const response = await request.post('/ocr/tasks', formData, { timeout: 310000 })

  return response as unknown as TaskSubmitResponse
}

/**
 * 查询任务状态
 */
export async function getOcrTaskStatus(taskId: string): Promise<TaskStatusResponse> {
  const response = await request.get(`/ocr/tasks/${taskId}`)
  return response as unknown as TaskStatusResponse
}

/**
 * 获取 OCR 任务结果下载 URL
 */
export function getOcrTaskResultDownloadUrl(taskId: string): string {
  return `/api/ocr/tasks/${taskId}/result`
}

/**
 * 轮询 OCR 任务直到终态（completed/failed），返回最终状态。
 * @param taskId 任务 id
 * @param timeoutMs 最长等待（默认 120s，本地 CPU pipeline 单图通常 10~40s）
 */
export async function waitOcrTaskDone(taskId: string, timeoutMs = 120000): Promise<TaskStatusResponse> {
  const started = Date.now()
  for (;;) {
    const status = await getOcrTaskStatus(taskId)
    if (status.status === 'completed' || status.status === 'failed') return status
    if (Date.now() - started > timeoutMs) {
      const err = new Error('OCR 识别超时，请稍后重试或直接输入答案')
      err.name = 'OcrTimeout'
      throw err
    }
    await new Promise((r) => setTimeout(r, 2000))
  }
}

/**
 * 拉取 OCR 结果 ZIP 并解出文本：优先取首个 .md（MinerU 产物），
 * 退而求其次拼接 .txt；都没有则抛错。
 * 单图作答场景产物只有一个 md，这里不做多文件拼装。
 */
export async function fetchOcrResultText(taskId: string): Promise<string> {
  const resp = await request.get(`/ocr/tasks/${taskId}/result`, { responseType: 'arraybuffer' })
  const zip = await JSZip.loadAsync(resp as unknown as ArrayBuffer)
  const mdName = Object.keys(zip.files).find((n) => n.toLowerCase().endsWith('.md'))
  if (mdName) {
    const text = await zip.files[mdName].async('string')
    return text.trim()
  }
  const txtName = Object.keys(zip.files).find((n) => n.toLowerCase().endsWith('.txt'))
  if (txtName) {
    const text = await zip.files[txtName].async('string')
    return text.trim()
  }
  throw new Error('OCR 结果中没有文本内容')
}

/**
 * 拍照/选图 → 提交 OCR → 等待完成 → 解出文字。
 * 简答题拍照作答的组合入口（公式/表格关闭提速，中文）。
 */
export async function ocrImageToText(file: File): Promise<string> {
  const submit = await submitOcrTask([file], {
    lang: 'ch',
    formula_enable: false,
    table_enable: false,
    start_page_id: 0,
    end_page_id: 0,
  })
  const status = await waitOcrTaskDone(submit.task_id)
  if (status.status === 'failed') {
    throw new Error(status.error || 'OCR 识别失败')
  }
  return fetchOcrResultText(submit.task_id)
}
