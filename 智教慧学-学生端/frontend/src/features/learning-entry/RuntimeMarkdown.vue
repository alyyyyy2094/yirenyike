<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import type { Diagram } from './lesson/layout'
import type { RuntimeVisualFocus } from '@/api/teachingRuntime'
import { matchFrame } from './lesson/anchor'
import { ids, topics, terms, type Topic } from './labs/models'

import { Marked, Renderer } from 'marked'
import { renderKatex } from '@/utils/mathRender'
import { stripInternalLabels } from './runtimeChat'

const CourseNeighborhood = defineAsyncComponent(() => import('./lesson/CourseNeighborhood.vue'))
const StudyLab = defineAsyncComponent(() => import('./labs/StudyLab.vue'))
const props = defineProps<{
  text: string
  scene?: Diagram
  courseId?: number | null
  preview?: boolean
  canAsk?: boolean
  turnId?: string
  visualId?: string
}>()
const emit = defineEmits<{ ask: [question:string, focus?:RuntimeVisualFocus]; seek: [frame:number]; preview: [frame:number|null] }>()
const root = ref<HTMLElement>()
const mount = shallowRef<HTMLElement>()
const current = ref<Topic>()
const concept = ref('')
const quote = ref('')
const top = ref(0)
const exploring = ref(false)
function dismiss() {
  concept.value = ''
  quote.value = ''
  exploring.value = false
}
function close() {
  mount.value?.previousElementSibling?.setAttribute('aria-expanded','false')
  mount.value = undefined
  current.value = undefined
  dismiss()
}
watch(() => props.text, close)
// 只在本段开始选择后跟踪选区，兼容触摸调整和键盘扩选。
function trackSelection() {
  document.addEventListener('selectionchange', selectText)
}
function stopTracking() {
  document.removeEventListener('selectionchange', selectText)
}
onBeforeUnmount(stopTracking)
function selectText() {
  const selection = window.getSelection()
  if (!props.canAsk || !root.value || !selection?.rangeCount || selection.isCollapsed) return
  const range = selection.getRangeAt(0)
  if (!root.value.contains(range.commonAncestorContainer) || selection.anchorNode?.parentElement?.closest('.lab-inline')) {
    stopTracking()
    return
  }
  const part = selection.toString().trim().slice(0, 400)
  if (!part) return
  dismiss()
  quote.value = part
  top.value = range.getBoundingClientRect().bottom - root.value.getBoundingClientRect().top
}
function activate(event: MouseEvent) {
  if (window.getSelection()?.toString().trim() && quote.value) { selectText(); return }
  const replay = (event.target as Element).closest<HTMLElement>('[data-replay]')
  if (replay) {
    emit('seek',Number(replay.dataset.replay))
    return
  }
  const target = (event.target as Element).closest<HTMLElement>('[data-term],[data-topic]')
  if (!target) {
    if (!(event.target as Element).closest('.lab-inline')) dismiss()
    return
  }
  const wasOpen = target.getAttribute('aria-expanded') === 'true'
  dismiss()
  if (!root.value) return
  if (target.dataset.topic) {
    close()
    if (wasOpen) return
    current.value = target.dataset.topic as Topic
    mount.value = target.nextElementSibling as HTMLElement
    target.setAttribute('aria-expanded','true')
  } else {
    concept.value = target.dataset.term || ''
    top.value = target.getBoundingClientRect().bottom - root.value.getBoundingClientRect().top
  }
}
function hoverPreview(event: PointerEvent) {
  if (event.type === 'pointerout' && (event.relatedTarget as Element | null)?.closest?.('[data-replay]')) return
  const replay = (event.target as Element | null)?.closest?.<HTMLElement>('[data-replay]')
  emit('preview', replay ? Number(replay.dataset.replay) : null)
}
function ask(action: string) {
  stopTracking()
  const quoteText = quote.value || concept.value
  const frame = props.scene ? matchFrame(props.scene, quoteText) : undefined
  const focus: RuntimeVisualFocus | undefined = props.visualId ? {
    artifact_id: props.visualId,
    ...(frame !== undefined && props.scene ? { frame_id: props.scene.frames[frame]?.id } : {}),
  } : undefined
  emit('ask', '关于「' + quoteText + '」，' + action, focus)
  window.getSelection()?.removeAllRanges()
  dismiss()
}

function askNeighborhood(question: string, focus?: RuntimeVisualFocus) {
  emit('ask', question, focus)
  dismiss()
}

function focusFrame(frameId: string) {
  const target = root.value?.querySelector<HTMLElement>(`[data-frame="${frameId.replace(/"/g, '\\"')}"]`)
  if (!target) return
  target.scrollIntoView({ block: 'center', behavior: 'smooth' })
  target.classList.add('frame-focus')
  window.setTimeout(() => target.classList.remove('frame-focus'), 1800)
}
defineExpose({ focusFrame })

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[char] || '')
}

const renderer = new Renderer()
renderer.html = ({ raw }) => escapeHtml(raw)
renderer.image = ({ text }) => escapeHtml(text)
renderer.link = function ({ href, tokens }) {
  const label = this.parser.parseInline(tokens)
  if (!/^https?:\/\//i.test(href)) return label
  return '<a href="' + escapeHtml(href) + '" target="_blank" rel="noopener noreferrer">' + label + '</a>'
}
const parser = new Marked({ renderer, gfm: true, breaks: false })

const html = computed(() => {
  const template = document.createElement('template')
  template.innerHTML = parser.parse(stripInternalLabels(props.text), { async: false })
  const textNodes = document.createTreeWalker(template.content, NodeFilter.SHOW_TEXT)
  const parts: Text[] = []
  while (textNodes.nextNode()) {
    const part = textNodes.currentNode as Text
    if (part.data.includes('$') && !part.parentElement?.closest('code, pre, a')) parts.push(part)
  }
  for (const part of parts) {
    const math = document.createElement('template')
    math.innerHTML = escapeHtml(part.data).replace(
      /\$\$([\s\S]+?)\$\$|\$([^\n$]+)\$/g,
      (_, block, inline) => renderKatex(block || inline, Boolean(block)),
    )
    part.replaceWith(math.content)
  }
  // 只重排原文中明确标注的语义和线性流程，不推断图中的分支或结论。
  for (const paragraph of template.content.querySelectorAll('p')) {
    const text = paragraph.textContent?.trim() ?? ''
    if (/^(?:结论|核心思路|关键点|要点|重点|提示|记住)\s*[:：]/.test(text)) paragraph.classList.add('takeaway')
    if (/^(?:注意|易错点|常见错误|误区|易错)\s*[:：]/.test(text)) paragraph.classList.add('caution')
    if (paragraph.children.length || text.includes('\n') || text.length > 160) continue
    const nodes = text.split(/\s*→\s*/)
    if (nodes.length < 3 || nodes.length > 9 || nodes.some(v => !v || v.length > 14 || /[。，；！？]/.test(v))) continue
    const flow = document.createElement('ol')
    flow.className = nodes.length <= 5 && nodes.every(v => v.length <= 2) ? 'inline-flow brief' : 'inline-flow'
    flow.setAttribute('aria-label', '顺序示意')
    for (const node of nodes) {
      const item = document.createElement('li')
      item.textContent = node
      flow.append(item)
    }
    paragraph.replaceWith(flow)
  }
  // 只增强正文，不修改代码、公式、引用或原有链接。
  const seen = new Set<string>()
  const termsPattern = new RegExp(Object.keys(terms).sort((a,b) => b.length-a.length).join('|'), 'g')
  const offered = new Set<Topic>()
  for (const paragraph of Array.from(template.content.children).filter(el => el.tagName === 'P')) {
    const walker = document.createTreeWalker(paragraph, NodeFilter.SHOW_TEXT)
    const eligible: Text[] = []
    while (walker.nextNode()) {
      const node = walker.currentNode as Text
      if (!node.parentElement?.closest('code, a, .katex')) eligible.push(node)
    }
    const text = eligible.map(node => node.data).join('')
    for (const node of eligible) {
      const fragment = document.createDocumentFragment()
      let last = 0
      for (const match of node.data.matchAll(termsPattern)) {
        const term = match[0]
        if (seen.has(term) || seen.size >= 5) continue
        seen.add(term)
        const button = document.createElement('button')
        button.type = 'button'
        button.dataset.term = term
        button.textContent = term
        button.title = '查看术语解释'
        fragment.append(node.data.slice(last,match.index),button)
        last = match.index! + term.length
      }
      if (last) {
        fragment.append(node.data.slice(last))
        node.replaceWith(fragment)
      }
    }
    if (props.preview || offered.size >= 2) continue
    const options = ids.filter(id => !offered.has(id) && topics[id][2].test(text))
    const topic = options.find(id => !['growth','predict','map'].includes(id)) ?? options[0]
    if (!topic) continue
    offered.add(topic)
    const trigger = document.createElement('button')
    trigger.type = 'button'
    trigger.dataset.topic = topic
    trigger.setAttribute('aria-expanded','false')
    trigger.textContent = '动手试试 · ' + topics[topic][0]
    trigger.setAttribute('aria-label',trigger.textContent)
    paragraph.after(trigger, document.createElement('div'))
  }
  if (props.scene) {
    for (const item of template.content.querySelectorAll('p,li')) {
      if (item.querySelector('pre,code,li,a,.katex') || item.closest('.inline-flow')) continue
      const index = matchFrame(props.scene,item.textContent || '')
      if (index === undefined) continue
      const replay = document.createElement('button')
      replay.type = 'button'
      replay.dataset.replay = String(index)
      replay.dataset.frame = props.scene.frames[index]?.id ?? ''
      replay.textContent = '↶ 回看这步'
      item.append(replay)
    }
  }
  return template.innerHTML
})
</script>

<template>
  <div class="runtime-markdown" @keydown.esc="close">
    <div ref="root" @click="activate" @selectstart="trackSelection" @pointerup="selectText" @keyup.shift="selectText"
      @pointerover="hoverPreview" @pointerout="hoverPreview" @pointerleave="emit('preview', null)" v-html="html" />
    <Teleport v-if="mount && current" :to="mount">
      <div class="lab-inline" @pointerup.stop @click.stop>
        <small>独立示例 · {{ topics[current][1] }}</small>
        <StudyLab :topic="current"/>
        <button type="button" @click="close">收起实验</button>
      </div>
    </Teleport>
    <aside v-if="concept || quote" class="reading-pop" :style="{top:top+'px'}">
      <button type="button" aria-label="关闭浮窗" @click="dismiss">×</button>
      <div v-if="concept"><b>{{ concept }}</b> · {{ terms[concept] }}</div>
      <div v-else>已选「{{ quote.slice(0,26) }}{{ quote.length>26?'…':'' }}」</div>
      <button v-if="concept" type="button" @click="exploring=!exploring">{{ exploring ? '收起关联' : '知识关联' }}</button>
      <template v-if="canAsk">
        <button type="button" @click="ask('请换个说法解释一下。')">解释一下</button>
        <button type="button" @click="ask('请举一个具体例子。')">举个例子</button>
        <button type="button" @click="ask('请画图说明。')">画图说明</button>
        <button type="button" @click="ask('我想问：')">追问</button>
      </template>
      <CourseNeighborhood v-if="exploring && courseId" :query="concept" :course-id="courseId" :turn-id="turnId"
        :can-ask="!!canAsk" @ask="askNeighborhood" />
      <StudyLab v-else-if="exploring" topic="map" :start="concept" />
    </aside>
  </div>
</template>

<style scoped>
.runtime-markdown { font-size: 16px; line-height: 1.85; overflow-wrap: anywhere; color: var(--text-primary); }
.runtime-markdown :deep(p) { margin: 0 0 .9em; }
.runtime-markdown :deep(:is(h1,h2,h3,h4)) { font-size: 1.12em; line-height: 1.45; margin: 1.4em 0 .6em; font-weight: 680; }
.runtime-markdown :deep(strong) {
  font-weight: 700;
  background: linear-gradient(transparent 65%, var(--accent-soft) 65%);
  box-decoration-break: clone;
}
.runtime-markdown :deep(:is(ol,ul)) { padding-inline-start: 1.6em; margin: .6em 0 1em; }
.runtime-markdown :deep(li + li) { margin-top: .36em; }
.runtime-markdown :deep(li::marker) { color: var(--color-primary); font-weight: 650; }
.runtime-markdown :deep(:is(blockquote,.takeaway,.caution)) {
  --ink: var(--color-primary);
  padding: 12px 18px; margin: 1em 0; border-left: 3px solid var(--ink);
  background: color-mix(in srgb, var(--ink) 7%, var(--bg-secondary)); border-radius: 0 10px 10px 0;
}
.runtime-markdown :deep(.caution) { --ink: var(--orange); }
.runtime-markdown :deep(blockquote) { --ink: var(--text-tertiary); }
.runtime-markdown :deep(:is(blockquote,.takeaway,.caution) > :last-child) { margin-bottom: 0; }
.runtime-markdown :deep(ol.inline-flow) {
  list-style: none; display: flex; flex-wrap: wrap; align-items: center;
  gap: 10px 30px; padding: 4px 0;
}
.runtime-markdown :deep(.inline-flow > li) {
  font-size: 14px; line-height: 1.55; padding: 8px 13px; position: relative; margin: 0;
  border: 1px solid var(--border-strong); border-radius: 9px; background: var(--bg-secondary);
}
.runtime-markdown :deep(.inline-flow > li:not(:last-child)::after) {
  content: '→'; position: absolute; right: -24px; top: 50%; translate: 0 -50%; color: var(--color-primary); font-size: 18px;
}
.runtime-markdown :deep(:not(pre,.code-lines) > code) { padding: 2px 6px; border-radius: 5px; background: var(--bg-content); font-size: .92em; }
.runtime-markdown :deep(:is(pre,.katex-display,table)) { overflow-x: auto; max-width: 100%; }
.runtime-markdown :deep(pre) { background: var(--bg-content); border-radius: 12px; padding: 16px 20px; font-size: 14px; line-height: 1.65; }
.runtime-markdown :deep(table) { display: block; border-collapse: collapse; margin-block: 16px; font-size: 14px; }
.runtime-markdown :deep(:is(td,th)) { padding: 8px 14px; border-bottom: 1px solid var(--bg-divider); }
.runtime-markdown :deep(th) { background: var(--bg-content); }
.runtime-markdown :deep(a) { color: var(--color-primary); text-decoration: underline; }
.runtime-markdown :deep(> :first-child) { margin-top: 0; }
.runtime-markdown :deep(> :last-child) { margin-bottom: 0; }
@media (max-width: 540px) {
  .runtime-markdown { font-size: 15px; }
  .runtime-markdown :deep(ol.brief) { gap: 8px 22px; }
  .runtime-markdown :deep(.brief > li) { padding: 6px 8px; }
  .runtime-markdown :deep(.brief > li:not(:last-child)::after) { right: -19px; font-size: 15px; }
  .runtime-markdown :deep(ol.inline-flow:not(.brief)) { flex-direction: column; align-items: stretch; gap: 24px; }
  .runtime-markdown :deep(.inline-flow:not(.brief) > li:not(:last-child)::after) { right: 50%; top: calc(100% + 12px); transform: rotate(90deg); }
}

.runtime-markdown { position:relative; display:flow-root; }
.runtime-markdown :deep(button[data-term]) { display:inline; color:inherit; font:inherit; padding:0; border:0; border-radius:0; border-bottom:1px dotted var(--color-primary); background:none; cursor:help; }
.runtime-markdown :deep(button[data-topic]),.reading-pop > button,.lab-inline>button { color:var(--color-primary); background:var(--accent-soft); padding:6px 10px; font:600 13px/1.6 var(--font-sans); border:0; border-radius:9px; cursor:pointer; margin:0 5px 6px 0; }
.runtime-markdown :deep(button[data-topic]) { margin-bottom:16px; }
.runtime-markdown :deep(button[data-topic]::after) { content:' ＋'; }
.runtime-markdown :deep(button[aria-expanded=true][data-topic]::after) { content:' －'; }
.lab-inline { margin:0 0 16px; }
.lab-inline>small { display:block; margin:0 0 8px; color:var(--text-secondary); }
.lab-inline>button { margin-top:8px; }
.reading-pop { max-height: min(460px,65dvh); overflow:auto; position:absolute; z-index:5; left:0; width:min(100%,380px); box-sizing:border-box; background:var(--bg-modal); padding:14px; box-shadow:0 8px 26px #24132324; border:1px solid var(--border-subtle); border-radius:14px; font-size:14px; }
.reading-pop > button:first-child { float:right; }
.reading-pop > div { margin-bottom:8px; }

.runtime-markdown :deep([data-replay]) {
  margin-left:6px; padding:2px 6px; border:none; background:none; color:var(--color-primary);
  font:600 13px/1.7 var(--font-sans); cursor:pointer; border-radius:6px;
}
.runtime-markdown :deep([data-replay]:hover) { background:var(--accent-soft); }
.runtime-markdown :deep([data-frame].frame-focus) { background: var(--accent-soft); box-shadow: 0 0 0 3px var(--accent-soft); }
</style>
