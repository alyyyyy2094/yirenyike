import request from '@/utils/request'

export interface VisualSpec {
  kind: 'graph' | 'tree' | 'linear' | 'array' | 'weights' | 'string'
  algorithm?: string
  nodes?: string[]
  edges?: Array<[string, string] | { source: string; target: string; weight?: number }>
  weighted_edges?: Array<[string, string, number]>
  directed?: boolean
  start?: string | null
  target?: string | number | null
  path_method?: string
  root?: string
  children?: Record<string, { left: string | null; right: string | null }>
  structure?: string
  capacity?: number | null
  operations?: Array<number | string | null>
  values?: Array<number | string>
  pivot_index?: number
  partition_scheme?: string
  weights?: number[]
  text?: string
  pattern?: string
  next_array?: number[]
  layout?: Record<string, unknown>
  title?: string
}

export interface VisualValidation {
  ok: boolean
  kind: string
  algorithm: string
  arguments: Record<string, unknown>
  errors: string[]
  preview: Record<string, unknown>
}

export interface RandomExample {
  example_id: string
  title: string
  algorithm: string
  section_codes: string[]
  methods: string[]
  arguments: Record<string, unknown>
  difficulty: string
  input_kind: string
  tags: string[]
  supports_practice: boolean
  supports_demo: boolean
  graph?: Record<string, unknown>
  diagram?: Record<string, unknown>
}

export const learningExamplesApi = {
  validate: (spec: VisualSpec) =>
    request.post<VisualValidation>('/learning/examples/validate', { spec }),

  random: (params: {
    section_code?: string
    method?: string
    algorithm?: string
    capability?: 'practice' | 'demo'
    exclude?: string
    seed?: number
  }) => request.get<RandomExample>('/learning/examples/random', { params }),
}
