/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** AgentArts 竞赛学生网页开关；默认关闭，仅比赛演示构建显式开启。 */
  readonly VITE_AGENTARTS_DEMO_ENABLED?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
