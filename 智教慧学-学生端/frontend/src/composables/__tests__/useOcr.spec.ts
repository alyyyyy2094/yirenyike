import { afterEach, expect, it, vi } from 'vitest'
import { getOcrTaskStatus, submitOcrTask } from '@/api/ocr'
import { useOcr } from '../useOcr'

vi.mock('@/api/ocr', () => ({ submitOcrTask: vi.fn(), getOcrTaskStatus: vi.fn() }))

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.resetAllMocks() })

it('超过十分钟仍保留服务端处理状态，随后正常完成并呈现真实批次进度', async () => {
  vi.useFakeTimers()
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: vi.fn() })
  vi.stubGlobal('window', { setTimeout, clearTimeout })
  vi.mocked(submitOcrTask).mockResolvedValue({ task_id: 'large-pdf', status: 'pending', status_url: '', result_url: '' })
  const processing = { task_id: 'large-pdf', status: 'processing' as const, file_names: ['教材.pdf'], created_at: '2026-10-14T00:00:00Z', completed_batches: 2, total_batches: 5 }
  vi.mocked(getOcrTaskStatus).mockResolvedValue(processing)
  const ocr = useOcr()
  await ocr.submitTask([] , { lang: 'ch', formula_enable: true, table_enable: true, start_page_id: 0, end_page_id: -1 })
  await vi.advanceTimersByTimeAsync(610000)
  expect(ocr.tasks.value[0].status).toBe('processing')
  expect(ocr.tasks.value[0].completedBatches).toBe(2)
  vi.mocked(getOcrTaskStatus).mockResolvedValue({ ...processing, status: 'completed', completed_batches: 5 })
  await vi.advanceTimersByTimeAsync(3000)
  expect(ocr.tasks.value[0].status).toBe('completed')
  expect(ocr.tasks.value[0].completedBatches).toBe(5)
})
