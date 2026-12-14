<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchCourses } from '@/api/practice'
import { fetchGraphList, fetchNodeNeighbors, searchNodes, type GraphNode, type KgGraphInfo, type NeighborsGraph, type SearchResult } from '@/api/knowledge'
import { useAuthStore } from '@/stores/auth'
import type { RuntimeVisualFocus } from '@/api/teachingRuntime'

const props = defineProps<{
  courseId:number
  query:string
  canAsk:boolean
  turnId?: string
  nodeId?: string
  graphName?: string
  nodeName?: string
}>()
const emit = defineEmits<{ ask:[question:string, focus?:RuntimeVisualFocus] }>()
const auth = useAuthStore()
const host = ref<HTMLElement>()
const query = ref(props.query || props.nodeName || '')
const graph = ref<KgGraphInfo>()
const result = ref<NeighborsGraph>()
const matches = ref<SearchResult['results']>([])
const trail = ref<{id:string;name:string}[]>([])
const busy = ref(false)
const notice = ref('')
const editing = ref(false)
const listMode = ref(false)
const center = computed(()=>result.value?.nodes.find(n=>n.id===result.value?.center_id))
const neighbors = computed(()=>result.value?.nodes.filter(n=>n.id!==center.value?.id) ?? [])
let revision = 0
let observer:IntersectionObserver|undefined
function state(node:GraphNode) {
  if (result.value?.mastery_status==='unavailable' || node.mastery===undefined) return '学情暂不可用'
  if (node.mastery===null) return '暂无记录'
  const evidence = node.answered_count
    ? ` · 作答 ${node.answered_count} 次${node.correct_count != null ? ` / 正确 ${node.correct_count}` : ''}`
    : ''
  return '掌握 '+Math.round(node.mastery*100)+'%'+(['none','low'].includes(node.mastery_confidence ?? 'none')?' · 证据少':'')+evidence
}
function edgeFor(node:GraphNode) {
  const root = center.value?.id
  return result.value?.edges.filter(e =>
    (e.source===root && e.target===node.id) || (e.target===root && e.source===node.id)) ?? []
}
function relations(node:GraphNode) {
  const root = center.value?.id
  return edgeFor(node).map(e=>{
    const prefix = e.prerequisite ? '先修 · ' : ''
    return e.source===root && e.target===node.id ? prefix+e.relationship_name+' →' : '← '+prefix+e.relationship_name
  }).join(' / ')
}
function reason(node:GraphNode) {
  return edgeFor(node).some(edge => edge.prerequisite) ? '图谱明确标注为先修关系。' : '教材中的关联关系，不等同于先修。'
}
async function load(id?:string,back=false) {
  const key = ++revision
  const course = props.courseId
  busy.value = true
  notice.value = ''
  matches.value = []
  try {
    if (!graph.value) {
      const [courses,graphs] = await Promise.all([fetchCourses(),fetchGraphList()])
      if (key!==revision) return
      const kg = courses.find(c=>c.course_id===course)?.kg_id
      graph.value = graphs.find(g=>g.id===kg && g.status==='completed')
      if (!graph.value) { notice.value='本课程没有可用的知识图谱。'; return }
    }
    const name = graph.value.graph_name
    if (!id && props.nodeId) {
      if (props.graphName && props.graphName !== name) {
        notice.value = '引用的课程图谱已变化，请重新选择节点。'
        return
      }
      result.value = undefined
      trail.value = []
      editing.value = false
      id = props.nodeId
    } else if (!id) {
      result.value = undefined
      trail.value = []
      editing.value = true
      if (!query.value.trim()) return
      const found = (await searchNodes(query.value.trim(), name)).results
      if (key!==revision) return
      if (found.length!==1) {
        matches.value = found
        notice.value = found.length?'选择教材中的具体节点':'没有匹配的课程节点，请换一个术语。'
        return
      }
      id = found[0].id
    }
    const data = await fetchNodeNeighbors(name,id,6,course)
    if (key!==revision) return
    if (data.center_id!==id || !data.nodes.some(n=>n.id===id)) throw Error()
    if (back) trail.value.pop()
    else if (center.value) trail.value.push({id:center.value.id,name:center.value.name})
    result.value = data
    editing.value = false
  } catch {
    if (key===revision) notice.value='暂时无法读取课程图谱，请重试。'
  } finally {
    if (key===revision) busy.value=false
  }
}
function reset() {
  revision++
  query.value = props.query || props.nodeName || ''
  graph.value = result.value = undefined
  trail.value = []
  matches.value = []
  notice.value = ''
  void load()
}
function focusFor(node:GraphNode):RuntimeVisualFocus|undefined {
  if (!graph.value) return undefined
  return {
    ...(props.turnId ? { base_turn_id: props.turnId } : {}),
    graph_name: graph.value.graph_name,
    node_id: node.id,
    node_name: node.name,
  }
}
function ask(node?:GraphNode) {
  if (!node) return
  emit('ask', `请结合当前课程图谱，解释「${node.name}」与相邻知识点的关系。`, focusFor(node))
}
function move(event:KeyboardEvent, delta:number) {
  const buttons = Array.from((event.currentTarget as HTMLElement).closest('.relation-list')?.querySelectorAll<HTMLButtonElement>('button[data-node]') ?? [])
  const index = buttons.indexOf(event.target as HTMLButtonElement)
  const next = buttons[index + delta]
  if (next) { event.preventDefault(); next.focus() }
}
watch(()=>[props.courseId,props.query,props.nodeId,props.graphName,auth.sessionVersion],reset)
onMounted(()=>{
  observer = new IntersectionObserver(entries=>{
    if (!entries.some(e=>e.isIntersecting)) return
    observer?.disconnect()
    void load()
  })
  if (host.value) observer.observe(host.value)
})
onBeforeUnmount(()=>{ revision++; observer?.disconnect() })
</script>

<template>
  <section ref="host" class="course-slice" aria-label="课程知识关联" :aria-busy="busy">
    <header>
      <b>课程知识关联</b>
      <span class="live">当前学情</span>
      <button v-if="trail.length" type="button" :disabled="busy" @click="load(trail[trail.length-1].id,true)">← {{ trail[trail.length-1].name }}</button>
      <button v-if="graph && center" type="button" @click="editing=!editing">查节点</button>
      <button v-if="center && neighbors.length" type="button" :aria-pressed="listMode" @click="listMode=!listMode">{{ listMode ? '图形' : '列表' }}</button>
      <router-link v-if="graph" :to="{path:'/student/knowledge',query:{graphId:graph.id,view:'graph'}}"
        target="_blank" rel="noopener noreferrer">完整图谱 ↗</router-link>
    </header>
    <form v-if="editing && graph" @submit.prevent="load()">
      <input v-model="query" aria-label="课程知识点" placeholder="输入课程知识点" maxlength="40">
      <button :disabled="busy || !query.trim()">查找</button>
    </form>
    <div v-if="notice || busy" role="status">{{ busy?'正在读取课程图谱…':notice }}
      <button v-if="notice && !matches.length" type="button" @click="reset">重试</button>
    </div>
    <button v-for="item in matches" :key="item.id" type="button" @click="load(item.id)">
      {{ item.name }} · {{ item.type }}　{{ item.description?.slice(0,56) || item.id }}
    </button>
    <template v-if="center && result">
      <div v-if="!listMode" :key="center.id" class="branch">
        <div class="origin"><strong>{{ center.name }}</strong><small>{{ state(center) }}</small></div>
        <div v-if="neighbors.length" class="links">
          <button v-for="node in neighbors" :key="node.id" type="button" :disabled="busy" @click="load(node.id)"
            :aria-label="`${relations(node)} ${node.name}，${state(node)}。${reason(node)}`">
            <span>{{ relations(node) }}</span><b>{{ node.name }}</b><small>{{ state(node) }}</small>
          </button>
        </div>
        <span v-else>暂无相邻节点</span>
      </div>
      <ol v-else class="relation-list" aria-label="相邻知识点列表">
        <li v-for="node in neighbors" :key="node.id">
          <button type="button" data-node :disabled="busy" @click="load(node.id)"
            :aria-label="`${relations(node)} ${node.name}，${state(node)}。${reason(node)}`"
            @keydown.down.prevent="move($event, 1)" @keydown.up.prevent="move($event, -1)">
            <span>{{ relations(node) }}</span><b>{{ node.name }}</b><small>{{ state(node) }}</small>
          </button>
          <button v-if="canAsk" type="button" class="ask" @click="ask(node)">追问</button>
        </li>
      </ol>
      <div v-if="neighbors.length" class="caption">连线表示教材中的实际关系，点击邻居可继续探索。图谱与学情为打开时实时读取，非历史对话的快照。{{ center.mastery_confidence==='low' || center.mastery==null ? '当前证据不足，暂不判断薄弱项。' : '' }}</div>
      <div v-if="center.description" class="description">{{ center.description }}</div>
      <footer>展示 {{ neighbors.length }} / {{ result.total_neighbors }} 个邻居
        <button v-if="canAsk" type="button" @click="ask(center)">追问这个节点</button>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.course-slice { margin:14px 0 22px; color:var(--text-primary); font-size:14px; line-height:1.55; container-type:inline-size; min-height:52px; }
header,footer,form { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin:8px 0; }
header b { margin-right:auto; }
header a,button { color:var(--color-primary); text-decoration:none; }
.live { padding:1px 7px; border-radius:999px; background:var(--bg-secondary); color:var(--text-secondary); font-size:12px; }
button,input { background:none; font:inherit; border:0; padding:5px 7px; border-radius:8px; text-align:left; }
button { cursor:pointer; }
button:hover { background:var(--accent-soft); }
input { border:1px solid var(--border-strong); color:inherit; min-width:0; flex:1; }
.branch { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,2fr); gap:32px; align-items:center; overflow-wrap:anywhere; margin:16px auto; max-width:630px; animation:rise var(--motion-base) var(--out); }
.origin { color:var(--color-primary); text-align:center; border-radius:12px; padding:12px 6px; background:var(--accent-soft); }
.links { position:relative; display:grid; gap:5px; }
.links::before,.links button::before { content:''; position:absolute; right:100%; top:50%; width:16px; border-top:1px solid var(--border-strong); }
.links::before { margin-right:16px; }
.links button { position:relative; display:flex; flex-wrap:wrap; gap:3px 8px; align-items:center; color:var(--text-primary); }
.links button::after { content:''; position:absolute; left:-16px; top:-3px; bottom:-3px; border-left:1px solid var(--border-strong); }
.links button:first-child::after { top:50%; }
.links button:last-child::after { bottom:50%; }
.links button span { color:var(--color-primary); font-size:12px; }
.caption { margin:8px 0; }
small,footer,.description { display:block; color:var(--text-secondary); font-size:13px; }
.links button { width:100%; }
.links small { margin-left:auto; }
footer { display:flex; justify-content:space-between; }
.relation-list { list-style:none; margin:12px 0; padding:0; display:grid; gap:6px; }
.relation-list li { display:flex; gap:4px; align-items:stretch; }
.relation-list button[data-node] { flex:1; display:flex; flex-wrap:wrap; gap:3px 8px; align-items:center; padding:7px 9px; border:1px solid var(--border-subtle); border-radius:8px; }
.relation-list button[data-node] span { color:var(--color-primary); font-size:12px; }
.relation-list button[data-node] small { margin-left:auto; }
.relation-list .ask { flex:0 0 auto; align-self:center; background:var(--accent-soft); }
.relation-list button[data-node]:focus-visible { outline:2px solid var(--color-primary); outline-offset:1px; }
@container (max-width:450px) {
  .links button {display:flex;flex-direction:column;align-items:flex-start;justify-content:center;width:100%}
  .links small { margin-left:0; }
  .origin small { text-wrap:balance; }
  .relation-list li { flex-direction:column; }
}
</style>
