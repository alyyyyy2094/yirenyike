import axios, { type AxiosRequestConfig } from 'axios'
import { accountSnapshot, isCurrentAccount } from './accountSession'
import { loginUrl } from './authRedirect'

const sessions = new WeakMap<object, ReturnType<typeof accountSnapshot>>()

const instance = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// 请求拦截器：注入 JWT token
instance.interceptors.request.use((config) => {
  sessions.set(config, accountSnapshot())
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截器：统一错误处理 + 自动解包 response.data
instance.interceptors.response.use(
  (response) => {
    const session = sessions.get(response.config)
    if (session && !isCurrentAccount(session)) throw new axios.CanceledError('账号已切换，丢弃旧响应')
    return response.data
  },
  (error) => {
    const session = error.config && sessions.get(error.config)
    if (session && !isCurrentAccount(session)) return Promise.reject(new axios.CanceledError('账号已切换，丢弃旧错误'))
    if (error.response?.status === 401) {
      // 只在非登录页面时清除 token 并跳转
      if (!window.location.pathname.includes('/login')) {
        localStorage.removeItem('token')
        window.location.href = loginUrl(window.location.pathname + (window.location.search || '') + (window.location.hash || ''))
      }
    }
    return Promise.reject(error)
  },
)

/**
 * 类型安全的请求封装 —— 响应拦截器已解包 response.data，
 * 这里将返回类型从 Promise<AxiosResponse<T>> 修正为 Promise<T>
 */
const request = {
  get<T = any>(url: string, config?: AxiosRequestConfig): Promise<T> {
    return instance.get(url, config) as Promise<T>
  },
  post<T = any>(url: string, data?: any, config?: AxiosRequestConfig): Promise<T> {
    return instance.post(url, data, config) as Promise<T>
  },
  put<T = any>(url: string, data?: any, config?: AxiosRequestConfig): Promise<T> {
    return instance.put(url, data, config) as Promise<T>
  },
  patch<T = any>(url: string, data?: any, config?: AxiosRequestConfig): Promise<T> {
    return instance.patch(url, data, config) as Promise<T>
  },
  delete<T = any>(url: string, config?: AxiosRequestConfig): Promise<T> {
    return instance.delete(url, config) as Promise<T>
  },
}

export default request
