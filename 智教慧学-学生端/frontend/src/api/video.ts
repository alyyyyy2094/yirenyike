import request from '@/utils/request'
import type { QuestionDraft } from '@/api/practice'

/** 视频笔记 —— 视频链接/本地视频 → 学习笔记（B 站 / YouTube / 本地；字幕优先转写兜底） */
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

export type NoteStyle = 'minimal' | 'detailed' | 'tutorial'

export interface VideoCapabilities {
  /** 多模态模型已配置（视频理解开关可用） */
  vl_ready: boolean
  vl_model: string | null
  /** whisper 模型已缓存（false = 首次转写会先下载模型，约 140MB） */
  whisper_cached: boolean
  whisper_model: string
  ffmpeg_ready: boolean
}

export interface SubmitVideoOptions {
  style?: NoteStyle
  screenshot?: boolean
  video_understanding?: boolean
}

/** 提交视频转笔记任务（异步，轮询 status 取结果） */
export const submitVideoNote = (
  url: string,
  options: SubmitVideoOptions = {},
): Promise<{ task_id: string; status: string; note_id: number }> => {
  return request.post('/video/notes', {
    url,
    style: options.style ?? 'minimal',
    screenshot: options.screenshot ?? true,
    video_understanding: options.video_understanding ?? false,
  })
}

/** 上传本地视频生成笔记（ffmpeg 提音频 → whisper 转写，不依赖任何平台接口） */
export const uploadLocalVideo = (
  file: File,
  options: SubmitVideoOptions = {},
): Promise<{ task_id: string; status: string; note_id: number }> => {
  const form = new FormData()
  form.append('file', file)
  form.append('style', options.style ?? 'minimal')
  form.append('screenshot', String(options.screenshot ?? true))
  form.append('video_understanding', String(options.video_understanding ?? false))
  return request.post('/video/notes/upload', form)
}

/** 能力探测（视频理解开关可用性等，明牌展示） */
export const fetchVideoCapabilities = (): Promise<VideoCapabilities> => {
  return request.get<VideoCapabilities>('/video/capabilities')
}

/** 轮询任务状态；terminal 时返回完整笔记（含 markdown） */
export const fetchVideoNoteStatus = (taskId: string): Promise<VideoNoteItem> => {
  return request.get<VideoNoteItem>(`/video/notes/status/${taskId}`)
}

/** 当前学生的视频笔记清单（新→旧，不含 markdown 正文） */
export const fetchVideoNotes = (): Promise<{ notes: VideoNoteItem[] }> => {
  return request.get<{ notes: VideoNoteItem[] }>('/video/notes')
}

/** 删除视频笔记（仅本人；顺带清理原片截图） */
export const deleteVideoNote = (id: number): Promise<{ deleted: number }> => {
  return request.delete(`/video/notes/${id}`)
}

/** 一键合并进图谱：backend 把笔记 markdown 转交既有 merge 管线（确认制在前端合并预览承载） */
export interface MergeNoteResult {
  task_id: string
  status: string
  target_graph_name: string
  kg_graph_id: number
  source_name: string
}

export const mergeVideoNote = (id: number, targetGraphId?: number): Promise<MergeNoteResult> => {
  return request.post(`/video/notes/${id}/merge`, { target_graph_id: targetGraphId ?? null })
}

/** 从视频笔记出练习题草稿（共用 ai 出题端点；确认制入库走 /practice/questions/ingest） */
export const generateQuestionsFromNote = (id: number, count = 5): Promise<{ questions: QuestionDraft[] }> => {
  return request.post(`/video/notes/${id}/questions/generate`, { count })
}

/** 笔记原文存入「我的资料」（不并图的独立动作；切片进默认检索域，deep 指定该资料可问答） */
export interface ArchiveNoteResult {
  material_id: number
  kg_graph_id: number
  filename: string
  chunks_ingested: number
  chunk_note: string
}

export const archiveVideoNote = (id: number, targetGraphId?: number): Promise<ArchiveNoteResult> => {
  return request.post(`/video/notes/${id}/archive`, { target_graph_id: targetGraphId ?? null })
}
