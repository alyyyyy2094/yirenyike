<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchCourses } from '@/api/practice'
import { fetchGraphList, fetchNodeNeighbors, searchNodes, type GraphNode, type KgGraphInfo, type NeighborsGraph, type SearchResult } from '@/api/knowledge'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ courseId:number; query:string; canAsk:boolean }>()
const emit = defineEmits<{ ask:[question:string] }>()
const auth = useAuthStore()
const host = ref<HTMLElement>()
const query = ref(props.query)
const graph = ref<KgGraphInfo>()
const result = ref<NeighborsGraph>()
const matches = ref<SearchResult['results']>([])
const trail = ref<{id:string;name:string}[]>([])
const busy = ref(false)
const notice = ref('')
const editing = ref(false)
const center = computed(()=>result.value?.nodes.find(n=>n.id===result.value?.center_id))
const neighbors = computed(()=>result.value?.nodes.filter(n=>n.id!==center.value?.id) ?? [])
let revision = 0
let observer:IntersectionObserver|undefined
function state(node:GraphNode) {
  if (result.value?.mastery_status==='unavailable' || node.mastery===undefined) return '学情暂不可用'
  if (node.mastery===null) return '暂无记录'
  return '掌握 '+Math.round(node.mastery*100)+'%'+(['none','low'].includes(node.mastery_confidence ?? 'none')?' · 证据少':'')
}
function relations(node:GraphNode) {
  const root = center.value?.id
  return result.value?.edges.flatMap(e=>{
    if (e.source===root && e.target===node.id) return [e.relationship_name+' →']
    if (e.target===root && e.source===node.id) return ['← '+e.relationship_name]
    return []
  }).join(' / ')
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
    if (!id) {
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
    if (key===revision) busy.value = false
  }
}
function reset() {
  revision++
  query.value = props.query
  graph.value = result.value = undefined
  trail.value = []
  matches.value = []
  notice.value = ''
  void load()
}
watch(()=>[props.courseId,props.query,auth.sessionVersion],reset)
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
      <button v-if="trail.length" type="button" :disabled="busy" @click="load(trail[trail.length-1].id,true)">← {{ trail[trail.length-1].name }}</button>
      <button v-if="graph && center" type="button" @click="editing=!editing">查节点</button>
      <router-link v-if="graph" :to="{path:'/student/knowledge',query:{graphId:graph.id,view:'graph'}}">完整图谱 ↗</router-link>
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
      <div :key="center.id" class="branch">
        <div class="origin"><strong>{{ center.name }}</strong><small>{{ state(center) }}</small></div>
        <div v-if="neighbors.length" class="links">
          <button v-for="node in neighbors" :key="node.id" type="button" :disabled="busy" @click="load(node.id)">
            <span>{{ relations(node) }}</span><b>{{ node.name }}</b><small>{{ state(node) }}</small>
          </button>
        </div>
        <span v-else>暂无相邻节点</span>
      </div>
      <div v-if="neighbors.length" class="caption">连线表示教材中的实际关系，点击邻居可继续探索。{{ center.mastery_confidence==='low' || center.mastery==null ? '当前证据不足，暂不判断薄弱项。' : '' }}</div>
      <div v-if="center.description" class="description">{{ center.description }}</div>
      <footer>当前学情 · 展示 {{ neighbors.length }} / {{ result.total_neighbors }} 个邻居
        <button v-if="canAsk" type="button" @click="emit('ask','请结合当前课程图谱，解释「'+center.name+'」与相邻知识点的关系。')">追问这个节点</button>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.course-slice { margin:14px 0 22px; color:var(--text-primary); font-size:14px; line-height:1.55; container-type:inline-size; min-height:52px; }
header,footer,form { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin:8px 0; }
header b { margin-right:auto; }
header a,button { color:var(--color-primary); text-decoration:none; }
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
@container (max-width:450px) { .links button {display:flex;flex-direction:column;align-items:flex-start;justify-content:center;width:100%} .links small { margin-left:0; }
.origin small { text-wrap:balance; } }
</style>
