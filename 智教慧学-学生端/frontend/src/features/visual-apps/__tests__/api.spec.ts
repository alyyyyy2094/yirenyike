import { expect,it,vi } from 'vitest'
import { explicitlyVisual,startAlongsideText } from '../api'
import request from '@/utils/request'
vi.mock('@/utils/request',()=>({default:{get:vi.fn(),post:vi.fn()}}))

it('明确要求和文字限制',()=>{
  expect(explicitlyVisual('两个栈共享空间，然后画流程图')).toBe(true)
  expect(explicitlyVisual('只要文字，不要流程图')).toBe(false)
  expect(explicitlyVisual('什么是栈')).toBe(false)
})
it('提前生成沿用回合幂等键，尊重明确请求且切换会话时不生成',async()=>{
  vi.mocked(request.get).mockResolvedValue({trigger:'smart'})
  vi.mocked(request.post).mockResolvedValue({job_id:'j'})
  expect(await startAlongsideText('a',()=>true)).toBe('j')
  expect(request.post).toHaveBeenCalledWith('/visual-apps/jobs',expect.objectContaining({request_id:'auto:workspace:a',mode:'auto'}))
  await startAlongsideText('a',()=>false)
  vi.mocked(request.get).mockResolvedValue({trigger:'explicit'})
  await startAlongsideText('b',()=>true)
  expect(request.post).toHaveBeenCalledTimes(2)
  expect(request.post).toHaveBeenLastCalledWith('/visual-apps/jobs',expect.objectContaining({mode:'explicit'}))
})
