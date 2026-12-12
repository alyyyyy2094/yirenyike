import baseRequest from '@/utils/request'
import { STUDENT_AGENTARTS_CHAT } from '@/router/paths'
import type { AxiosRequestConfig } from 'axios'

// 竞赛页的任务区沿用原请求体和请求号，模型操作也交给云端。纯读取仍走业务接口。
export function workspaceActionPath(url: string, page: string) {
  return page.replace(/\/$/, '') === STUDENT_AGENTARTS_CHAT && url.startsWith('/learning/')
    ? '/agentarts/workspace/runtime/actions/' + url.slice('/learning/'.length)
    : url
}

const request = {
  ...baseRequest,
  post<T>(url: string, data?: unknown, config?: AxiosRequestConfig) {
    const path = workspaceActionPath(url, typeof window === 'undefined' ? '' : window.location.pathname)
    return baseRequest.post<T>(path, data, path === url ? config : { ...config, timeout: 125000 })
  },
}

export default request
