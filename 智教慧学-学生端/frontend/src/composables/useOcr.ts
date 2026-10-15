// frontend/src/composables/useOcr.ts
import { ref, onUnmounted, computed, watch } from 'vue'
import { submitOcrTask, getOcrTaskStatus, type OcrParams, type TaskStatusResponse } from '@/api/ocr'
import { accountSnapshot, accountStorageKey, isCurrentAccount } from '@/utils/accountSession'

export interface OcrTask {
  taskId: string
  fileNames: string[]
  status: 'pending' | 'processing' | 'completed' | 'failed'
  createdAt: string
  startedAt?: string
  completedAt?: string
  error?: string
  completedBatches?: number
  totalBatches?: number
}

const POLL_INTERVAL = 3000 // 3 秒
export function useOcr() {
  const account = accountSnapshot()
  const storageKey = accountStorageKey('ocr-tasks')
  const tasks = ref<OcrTask[]>([])
  try {
    const saved = JSON.parse((storageKey && localStorage.getItem(storageKey)) || '[]')
    if (Array.isArray(saved)) tasks.value = saved.filter(t => typeof t?.taskId === 'string').slice(0, 50)
  } catch { /* 本地存储不可用时继续本次会话 */ }
  watch(tasks, value => {
    try { if (storageKey && isCurrentAccount(account)) localStorage.setItem(storageKey, JSON.stringify(value.slice(0, 50))) } catch { /* 不影响轮询 */ }
  }, { deep: true })
  const submitCount = ref(0)
  const isSubmitting = computed(() => submitCount.value > 0)
  const pollingTimers = ref<Map<string, number>>(new Map())
  const activePolling = new Set<string>()

  /**
   * 提交 OCR 任务
   */
  async function submitTask(files: File[], params: OcrParams): Promise<void> {
    submitCount.value++
    try {
      const response = await submitOcrTask(files, params)

      const task: OcrTask = {
        taskId: response.task_id,
        fileNames: response.file_names ?? files.map(f => f.name),
        status: 'pending',
        createdAt: response.created_at ?? new Date().toISOString(),
      }

      tasks.value.unshift(task)

      // 开始轮询
      startPolling(task.taskId)
    } finally {
      submitCount.value--
    }
  }

  /**
   * 开始轮询任务状态
   */
  function startPolling(taskId: string): void {
    let failCount = 0

    activePolling.add(taskId)

    const poll = async () => {
      // 检查是否还在活跃轮询列表中
      if (!activePolling.has(taskId)) {
        return
      }

      try {
        const status = await getOcrTaskStatus(taskId)
        failCount = 0

        updateTaskFromResponse(taskId, status)

        // 如果任务还在进行中，继续轮询
        if (status.status === 'pending' || status.status === 'processing') {
          if (activePolling.has(taskId)) {
            const timer = window.setTimeout(poll, POLL_INTERVAL)
            pollingTimers.value.set(taskId, timer)
          }
        } else {
          // 任务完成，从活跃轮询列表中移除
          activePolling.delete(taskId)
        }
      } catch (error: any) {
        if (error?.response?.status === 404) {
          updateTaskStatus(taskId, 'failed', '任务记录已过期或 AI 服务已重启，请重新上传文件')
          activePolling.delete(taskId)
          return
        }
        failCount++

        // 连续失败 3 次后延长轮询间隔
        const interval = failCount >= 3 ? 10000 : POLL_INTERVAL
        if (activePolling.has(taskId)) {
          const timer = window.setTimeout(poll, interval)
          pollingTimers.value.set(taskId, timer)
        }
      }
    }

    // 立即开始第一次轮询
    poll()
  }

  /**
   * 更新任务状态
   */
  function updateTaskStatus(taskId: string, status: OcrTask['status'], error?: string): void {
    const task = tasks.value.find(t => t.taskId === taskId)
    if (task) {
      task.status = status
      if (error) task.error = error
    }
  }

  /**
   * 从响应更新任务
   */
  function updateTaskFromResponse(taskId: string, status: TaskStatusResponse): void {
    const task = tasks.value.find(t => t.taskId === taskId)
    if (!task) return

    task.status = status.status as OcrTask['status']
    task.fileNames = status.file_names ?? task.fileNames
    task.createdAt = status.created_at ?? task.createdAt
    task.startedAt = status.started_at
    task.completedAt = status.completed_at
    task.error = status.error
    task.completedBatches = status.completed_batches
    task.totalBatches = status.total_batches
  }

  /**
   * 移除任务
   */
  function removeTask(taskId: string): void {
    // 停止轮询
    activePolling.delete(taskId)

    // 清除轮询定时器
    const timer = pollingTimers.value.get(taskId)
    if (timer) {
      window.clearTimeout(timer)
      pollingTimers.value.delete(taskId)
    }

    // 从列表中移除
    const index = tasks.value.findIndex(t => t.taskId === taskId)
    if (index > -1) {
      tasks.value.splice(index, 1)
    }
  }

  for (const task of tasks.value) {
    if (task.status === 'pending' || task.status === 'processing') startPolling(task.taskId)
  }

  // 组件卸载时清理所有定时器
  onUnmounted(() => {
    activePolling.clear()

    pollingTimers.value.forEach((timer) => {
      window.clearTimeout(timer)
    })
    pollingTimers.value.clear()
  })

  return {
    tasks,
    isSubmitting,
    submitTask,
    removeTask,
  }
}
