import { ref } from 'vue'
import type { RuntimeMaterial } from '@/api/teachingRuntime'
import { fetchOcrResultText, getOcrTaskStatus, submitOcrTask } from '@/api/ocr'
import { useDocumentLimits } from '@/composables/useDocumentLimits'

interface RuntimeAttachmentOptions {
  busy: () => boolean
  waitId: () => string
  scopeVersion: () => number
}

/**
 * 对话附件读取：文本/CSV 直接解码，PDF/图片走 OCR。
 *
 * 只持有附件草稿和读取状态；发送、任务模式和回合流仍由面板控制。
 */
export function useRuntimeAttachment(options: RuntimeAttachmentOptions) {
  const material = ref<RuntimeMaterial | null>(null)
  const materialStatus = ref('')
  const materialBusy = ref(false)
  const pdfSelection = ref<{ file: File; start: number | string; end: number | string } | null>(null)
  const { fileError } = useDocumentLimits()

  async function chooseMaterial(event: Event) {
    const input = event.target as HTMLInputElement
    const file = input.files?.[0]
    input.value = ''
    if (!file || materialBusy.value || options.busy() || options.waitId()) return
    const extension = file.name.split('.').pop()?.toLowerCase()
    const kind: RuntimeMaterial['kind'] | undefined = extension === 'csv' ? 'csv'
      : extension === 'txt' || extension === 'md' ? 'text'
      : extension === 'pdf' ? 'pdf_ocr'
      : extension && ['png', 'jpg', 'jpeg', 'webp'].includes(extension) ? 'image_ocr' : undefined
    if (!kind) {
      materialStatus.value = '支持文本、Markdown、CSV、PDF 和 PNG、JPEG、WebP 图片。'
      return
    }
    if (kind === 'pdf_ocr') {
      pdfSelection.value = { file, start: 1, end: 1 }
      materialStatus.value = ''
      return
    }
    pdfSelection.value = null
    await readMaterial(file, kind)
  }

  async function readPdfSelection() {
    const selection = pdfSelection.value
    if (!selection || materialBusy.value || options.busy() || options.waitId()) return
    const start = Number(selection.start)
    const end = selection.end === '' ? -1 : Number(selection.end)
    if (!Number.isSafeInteger(start) || start < 1 || !Number.isSafeInteger(end) || (end !== -1 && end < start)) {
      materialStatus.value = '请填有效的起止页，留空结束页可读到末页。'
      return
    }
    pdfSelection.value = null
    await readMaterial(selection.file, 'pdf_ocr', start, end)
  }

  async function readMaterial(file: File, kind: RuntimeMaterial['kind'], start = 1, end = 1) {
    const sourceScope = options.scopeVersion()
    materialBusy.value = true
    materialStatus.value = '正在读取附件…'
    const pageLabel = end === start ? `第 ${start} 页` : `第 ${start} 页至${end < 0 ? '末页' : `第 ${end} 页`}`
    const location = kind === 'pdf_ocr' ? ' · ' + pageLabel : ''
    try {
      let extracted: string
      if (kind === 'text' || kind === 'csv') {
        if (file.size > 65536) throw new Error('附件过长，请选取需要讨论的段落或表格。')
        extracted = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()).trim()
      } else {
        const problem = fileError(file)
        if (problem) throw new Error(problem)
        materialStatus.value = kind === 'pdf_ocr' ? `正在识别 PDF ${pageLabel}…` : '正在识别题图…'
        const task = await submitOcrTask([file], {
          lang: 'ch', formula_enable: true, table_enable: true, start_page_id: start - 1,
          end_page_id: end < 0 ? -1 : end - 1,
        })
        const deadline = Date.now() + (kind === 'pdf_ocr' ? 300000 : 120000)
        while (true) {
          if (sourceScope !== options.scopeVersion()) return
          const result = await getOcrTaskStatus(task.task_id)
          if (sourceScope !== options.scopeVersion()) return
          if (result.status === 'failed') throw new Error(result.error || '识别失败，可以粘贴题面。')
          if (result.status === 'completed') break
          if (kind === 'pdf_ocr' && result.total_batches) {
            materialStatus.value = `正在识别 ${pageLabel}，已完成 ${result.completed_batches ?? 0}/${result.total_batches} 批。`
          }
          if (Date.now() >= deadline) throw new Error('识别超时，可以粘贴题面继续。')
          await new Promise(resolve => window.setTimeout(resolve, 2000))
        }
        extracted = await fetchOcrResultText(task.task_id)
      }
      if (sourceScope !== options.scopeVersion()) return
      if (!extracted) throw new Error('附件里没有读到文字。')
      const name = file.name.replace(/[\r\n]/g, ' ').slice(0, 120 - location.length) + location
      material.value = { kind, name, text: extracted.slice(0, 6000) }
      materialStatus.value = extracted.length > 6000
        ? '仅载入前 6000 字，请检查范围后发送。'
        : '请核对摘录，尤其是公式、符号和表格。'
    } catch (exc) {
      if (sourceScope === options.scopeVersion()) {
        materialStatus.value = exc instanceof Error ? exc.message : String(exc)
      }
    } finally {
      if (sourceScope === options.scopeVersion()) materialBusy.value = false
    }
  }

  function clearMaterial() {
    material.value = null
    materialStatus.value = ''
  }

  function resetAttachment() {
    material.value = null
    materialStatus.value = ''
    materialBusy.value = false
    pdfSelection.value = null
  }

  return {
    material,
    materialStatus,
    materialBusy,
    pdfSelection,
    chooseMaterial,
    readPdfSelection,
    readMaterial,
    clearMaterial,
    resetAttachment,
  }
}
