import { inject, provide, type InjectionKey } from 'vue'
import {
  agentArtsWorkspaceEndpoint,
  createTeachingRuntimeApi,
  streamRuntimeEvents,
  teachingRuntimeApi,
} from '@/api/teachingRuntime'

const localRuntime = { api: teachingRuntimeApi, stream: streamRuntimeEvents }
const runtimeKey: InjectionKey<typeof localRuntime> = Symbol('工作台运行时连接')

export function provideAgentArtsRuntime() {
  provide(runtimeKey, {
    api: createTeachingRuntimeApi(agentArtsWorkspaceEndpoint),
    stream: (turnId, afterSeq, onEvent, signal) =>
      streamRuntimeEvents(turnId, afterSeq, onEvent, signal, agentArtsWorkspaceEndpoint),
  })
}

export function useRuntimeTransport() {
  return inject(runtimeKey, localRuntime)
}
