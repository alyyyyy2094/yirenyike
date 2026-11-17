import request from '@/utils/request'
import type { TraversalPreview } from './learningCoaching'

export interface DiscussionTurn {
  id: string
  created_at: string
  message: string
  topic: string
  reply: string
  source: { title: string; url?: string; chunk_id?: number; version?: string }
  section?: { uid: string; name: string; method: string; focus: string; can_practice: boolean }
  active_preview: string | null
  preview?: TraversalPreview
}

export type WorkspaceSection = { uid: string; name: string }

export const listWorkspaceSections = (courseId: number) =>
  request.get<{ sections: WorkspaceSection[] }>('/learning/workspace/discussion/sections', { params: { course_id: courseId } })

type DiscussionReply =
  | { handled: true; turn: DiscussionTurn }
  | { handled: true; reply: string }
  | { handled: false }

export const readDiscussion = (courseId: number) =>
  request.get<{ turns: DiscussionTurn[] }>('/learning/workspace/discussion', { params: { course_id: courseId } })

export const askDiscussion = (courseId: number, message: string, requestId: string, previewId?: string) =>
  request.post<DiscussionReply>('/learning/workspace/discussion', {
    course_id: courseId, message, request_id: requestId, ...(previewId ? { preview_id: previewId } : {}),
  })
