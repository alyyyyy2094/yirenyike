import request from '@/utils/request'
export type Kind = 'workspace'|'wrong'|'diagnosis'|'material'
export type Version = {app_id:string; version:number; title:string; favorite:boolean; instruction?:string; source?:{kind:Kind;id:string}}
export type Detail = Version & {
  head_version:number
  artifact:{html:string; runtime_version:string; state_schema:string}
  topic?:string
  verification: {tested?:string[]; checks?:{id:string;reason:string}[];data_policy?:string}
  state?:{schema:string; revision:number; last_seq:number; snapshot:Record<string,unknown>}
}
export const base = '/visual-apps'
export const preferenceOptions = {
  trigger:{smart:'智能',active:'积极',explicit:'仅明确请求'},
  complexity:{simple:'简洁',standard:'标准',detailed:'详细'},
  motion:{normal:'正常动效',reduced:'减少动效',manual:'手动播放'},
  layout:{auto:'自动布局',inline:'内嵌',split:'分栏'},
  code:{auto:'按需代码',first:'代码优先',hidden:'隐藏代码'},
}
export type Preferences = Record<keyof typeof preferenceOptions,string>
export function preferences(){ return request.get<Preferences>(base+'/preferences') }

export function explicitlyVisual(text:string){
  return !/(?:别|不要|无需|不用|不需要).{0,8}(?:图|动画|演示|实验)|只(?:用|要)?(?:纯)?文字/.test(text)
    && /(?:流程图|互动图|交互式|可视化|动画演示|模拟器|(?:做|生成|设计|来|给我).{0,24}实验|画.{0,12}图)/.test(text)
}

// 服务端按来源回合幂等，自动开关和独立作答在提交和发布时复核。
export function workspaceSubmission(id: string) {
  let payload: {source: {kind: 'workspace'; id: string}; request_id: string; mode: 'explicit' | 'auto'; instruction: string} | undefined
  return async (current: () => boolean) => {
    try {
      if (!payload) {
        const prefs = await preferences()
        const explicit = prefs.trigger === 'explicit'
        payload = {
          source: {kind: 'workspace', id}, request_id: 'auto:workspace:' + id,
          mode: explicit ? 'explicit' : 'auto',
          instruction: explicit ? '' : '根据原始需求判断是否需要互动实验',
        }
      }
      if (!current()) return
      const result = await request.post<{job_id: string}>(base + '/jobs', payload)
      return result.job_id || null
    } catch (error) {
      // 已尝试提交后不能因 404 推断旧图示可用，重试沿用原始回合及参数。
      return !payload && (error as {response?: {status?: number}})?.response?.status === 404 ? undefined : null
    }
  }
}

export function startAlongsideText(id: string, current: () => boolean) {
  return workspaceSubmission(id)(current)
}
