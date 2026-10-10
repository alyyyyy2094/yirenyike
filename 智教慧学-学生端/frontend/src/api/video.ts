import request from '@/utils/request'

/** 视频笔记 —— B 站链接 → 学习笔记（一期字幕优先，无字幕明牌失败） */
export interface VideoNoteItem {
  id: number
  task_id: string
  status: 'pending' | 'processing' | 'completed' | 'failed'
  error: string | null
  bvid: string | null
  p: number | null
  title: string | null
  uploader: string | null
  duration: number | null
  url: string | null
  subtitle_track: string | null
  llm_calls: number | null
  markdown?: string
  created_at: string | null
}

/** 提交视频转笔记任务（异步，轮询 status 取结果） */
export const submitVideoNote = (url: string): Promise<{ task_id: string; status: string; note_id: number }> => {
  return request.post('/video/notes', { url })
}

/** 轮询任务状态；terminal 时返回完整笔记（含 markdown） */
export const fetchVideoNoteStatus = (taskId: string): Promise<VideoNoteItem> => {
  return request.get<VideoNoteItem>(`/video/notes/status/${taskId}`)
}

/** 当前学生的视频笔记清单（新→旧，不含 markdown 正文） */
export const fetchVideoNotes = (): Promise<{ notes: VideoNoteItem[] }> => {
  return request.get<{ notes: VideoNoteItem[] }>('/video/notes')
}

/** 删除视频笔记（仅本人；不影响已合并进图谱的内容） */
export const deleteVideoNote = (id: number): Promise<{ deleted: number }> => {
  return request.delete(`/video/notes/${id}`)
}
