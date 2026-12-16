<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Diagram } from './lesson/layout'
import type { RuntimeVisualFocus } from '@/api/teachingRuntime'
import { matchFrame } from './lesson/anchor'
import { terms } from './labs/models'
import { placeSelectionPopover } from './selectionPopover'

import { Marked, Renderer } from 'marked'
import { renderKatex } from '@/utils/mathRender'
import { stripInternalLabels } from './runtimeChat'

const CourseNeighborhood = defineAsyncComponent(() => import('./lesson/CourseNeighborhood.vue'))
const props = defineProps<{
  text: string
  scene?: Diagram
  courseId?: number | null
  preview?: boolean
  canAsk?: boolean
  turnId?: string
  visualId?: string
}>()
const emit = defineEmits<{
  ask: [question: string, focus?: RuntimeVisualFocus]
  seek: [frame: number]
  preview: [frame: number | null]
  'generate-visual': [payload: { anchor_quote: string; selected_text?: string }]
}>()

const root = ref<HTMLElement>()
const popover = ref<HTMLElement>()
const concept = ref('')
const quote = ref('')
const anchorQuote = ref('')
const exploring = ref(false)
const anchorRect = ref<{ left: number; right: number; top: number; bottom: number } | null>(null)
const popoverSize = ref({ width: 0, height: 0 })
const position = ref({ left: 0, top: 0 })
let selecting = false
let selectionTimer: number | undefined
let observer: ResizeObserver | undefined

function clearSelectionTimer() {
  if (selectionTimer !== undefined) {
    window.clearTimeout(selectionTimer)
    selectionTimer = undefined
  }
}

function detachPopoverListeners() {
  window.removeEventListener('scroll', closePopover, true)
  window.removeEventListener('resize', closePopover)
  document.removeEventListener('pointerdown', onOutsidePointerDown, true)
  observer?.disconnect()
  observer = undefined
}

function onOutsidePointerDown(event: PointerEvent) {
  const target = event.target as Node | null
  if (target && (popover.value?.contains(target) || root.value?.contains(target))) return
  closePopover()
}

function closePopover() {
  clearSelectionTimer()
  detachPopoverListeners()
  concept.value = ''
  quote.value = ''
  anchorQuote.value = ''
  exploring.value = false
  anchorRect.value = null
  popoverSize.value = { width: 0, height: 0 }
}

function measurePopover() {
  if (!anchorRect.value || !popover.value) return
  const width = popover.value.offsetWidth
  const height = popover.value.offsetHeight
  popoverSize.value = { width, height }
  const placed = placeSelectionPopover(anchorRect.value, { width, height }, {
    width: window.innerWidth, height: window.innerHeight,
  })
  position.value = { left: placed.left, top: placed.top }
}

function openPopover(rect: DOMRect, payload: { concept?: string; quote?: string; anchorQuote?: string }) {
  detachPopoverListeners()
  concept.value = payload.concept || ''
  quote.value = payload.quote || ''
  anchorQuote.value = payload.anchorQuote || payload.quote || ''
  exploring.value = false
  anchorRect.value = { left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom }
  popoverSize.value = { width: 0, height: 0 }
  window.addEventListener('scroll', closePopover, true)
  window.addEventListener('resize', closePopover)
  document.addEventListener('pointerdown', onOutsidePointerDown, true)
  void nextTick(() => {
    measurePopover()
    if (typeof ResizeObserver !== 'undefined' && popover.value) {
      observer = new ResizeObserver(() => measurePopover())
      observer.observe(popover.value)
    }
  })
}

function blockTextFor(node: Node): string {
  const element = node.nodeType === Node.ELEMENT_NODE ? node as Element : node.parentElement
  const block = element?.closest('p,li,h1,h2,h3,h4,h5,h6,blockquote,td,th')
  if (block && root.value?.contains(block)) return (block.textContent || '').trim().slice(0, 4000)
  return ''
}

function confirmSelection() {
  if (!props.canAsk || selecting || !root.value) return
  const selection = window.getSelection()
  if (!selection || !selection.rangeCount || selection.isCollapsed) return
  const range = selection.getRangeAt(0)
  if (!root.value.contains(range.commonAncestorContainer)) return
  const parent = range.commonAncestorContainer.parentElement
  if (parent?.closest('pre,code,a,.katex,button')) return
  const selected = selection.toString().trim().slice(0, 400)
  if (!selected) return
  const anchorQuote = blockTextFor(range.commonAncestorContainer) || selected
  openPopover(range.getBoundingClientRect(), { quote: selected, anchorQuote })
}

function finishPointerSelection(event: PointerEvent) {
  document.removeEventListener('pointerup', finishPointerSelection, true)
  document.removeEventListener('pointercancel', cancelSelection, true)
  selecting = false
  const delay = event.pointerType === 'touch' ? 120 : 0
  clearSelectionTimer()
  selectionTimer = window.setTimeout(() => {
    selectionTimer = undefined
    confirmSelection()
  }, delay)
}

function cancelSelection() {
  document.removeEventListener('pointerup', finishPointerSelection, true)
  document.removeEventListener('pointercancel', cancelSelection, true)
  selecting = false
}

function startSelection(event: PointerEvent) {
  if (!props.canAsk) return
  const target = event.target as Element | null
  if (target?.closest('button[data-term], [data-replay], .reading-pop')) return
  selecting = true
  closePopover()
  document.addEventListener('pointerup', finishPointerSelection, true)
  document.addEventListener('pointercancel', cancelSelection, true)
}

function onDocumentKeyup(event: KeyboardEvent) {
  if (!props.canAsk || selecting || concept.value || quote.value) return
  if (!(event.key === 'Shift' || event.key === 'ArrowUp' || event.key === 'ArrowDown'
    || event.key === 'ArrowLeft' || event.key === 'ArrowRight' || event.key === 'Home'
    || event.key === 'End')) return
  if (event.shiftKey) return
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed || !selection.rangeCount) return
  if (!root.value?.contains(selection.getRangeAt(0).commonAncestorContainer)) return
  clearSelectionTimer()
  selectionTimer = window.setTimeout(() => {
    selectionTimer = undefined
    confirmSelection()
  }, 0)
}

function activate(event: MouseEvent) {
  if (selecting || selectionTimer !== undefined) return
  const replay = (event.target as Element).closest<HTMLElement>('[data-replay]')
  if (replay) {
    emit('seek', Number(replay.dataset.replay))
    return
  }
  const target = (event.target as Element).closest<HTMLElement>('[data-term]')
  if (!target) {
    if (!(event.target as Element).closest('.reading-pop')) closePopover()
    return
  }
  const selected = target.dataset.term || ''
  openPopover(target.getBoundingClientRect(), {
    concept: selected,
    anchorQuote: blockTextFor(target) || selected,
  })
}

function hoverPreview(event: PointerEvent) {
  if (event.type === 'pointerout' && (event.relatedTarget as Element | null)?.closest?.('[data-replay]')) return
  const replay = (event.target as Element | null)?.closest?.<HTMLElement>('[data-replay]')
  emit('preview', replay ? Number(replay.dataset.replay) : null)
}

function ask(action: string) {
  const quoteText = quote.value || concept.value
  const frame = props.scene ? matchFrame(props.scene, quoteText) : undefined
  const focus: RuntimeVisualFocus | undefined = props.visualId ? {
    artifact_id: props.visualId,
    ...(frame !== undefined && props.scene ? { frame_id: props.scene.frames[frame]?.id } : {}),
  } : undefined
  emit('ask', '关于「' + quoteText + '」，' + action, focus)
  window.getSelection()?.removeAllRanges()
  closePopover()
}

function askNeighborhood(question: string, focus?: RuntimeVisualFocus) {
  emit('ask', question, focus)
  closePopover()
}

function generateVisual() {
  const selected = quote.value || concept.value
  if (!selected.trim()) return
  emit('generate-visual', {
    anchor_quote: anchorQuote.value || selected,
    selected_text: selected,
  })
  window.getSelection()?.removeAllRanges()
  closePopover()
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
  for (const paragraph of template.content.querySelectorAll('p')) {
    const text = paragraph.textContent?.trim() ?? ''
    if (/^(?:结论|核心思路|关键点|要点|重点|提示|记住)\s*[:：]/.test(text)) paragraph.classList.add('takeaway')
    if (/^(?:注意|易错点|常见错误|误区|易错)\s*[:：]/.test(text)) paragraph.classList.add('caution')
    if (paragraph.children.length || text.includes('\n') || text.length > 160) continue
    const nodes = text.split(/\s*→\s*/)
    if (nodes.length < 3 || nodes.length > 9 || nodes.some(value => !value || value.length > 14 || /[。，；！？]/.test(value))) continue
    const flow = document.createElement('ol')
    flow.className = nodes.length <= 5 && nodes.every(value => value.length <= 2) ? 'inline-flow brief' : 'inline-flow'
    flow.setAttribute('aria-label', '顺序示意')
    for (const node of nodes) {
      const item = document.createElement('li')
      item.textContent = node
      flow.append(item)
    }
    paragraph.replaceWith(flow)
  }
  const seen = new Set<string>()
  const termsPattern = new RegExp(Object.keys(terms).sort((a, b) => b.length - a.length).join('|'), 'g')
  for (const paragraph of Array.from(template.content.children).filter(element => element.tagName === 'P')) {
    const walker = document.createTreeWalker(paragraph, NodeFilter.SHOW_TEXT)
    const eligible: Text[] = []
    while (walker.nextNode()) {
      const node = walker.currentNode as Text
      if (!node.parentElement?.closest('code, a, .katex')) eligible.push(node)
    }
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
        fragment.append(node.data.slice(last, match.index), button)
        last = match.index! + term.length
      }
      if (last) {
        fragment.append(node.data.slice(last))
        node.replaceWith(fragment)
      }
    }
  }
  if (props.scene) {
    for (const item of template.content.querySelectorAll('p,li')) {
      if (item.querySelector('pre,code,li,a,.katex') || item.closest('.inline-flow')) continue
      const index = matchFrame(props.scene, item.textContent || '')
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

watch(() => props.text, closePopover)
onMounted(() => window.addEventListener('keyup', onDocumentKeyup))
onBeforeUnmount(() => {
  cancelSelection()
  clearSelectionTimer()
  closePopover()
  window.removeEventListener('keyup', onDocumentKeyup)
})
</script>

<template>
  <div class="runtime-markdown" @keydown.esc="closePopover">
    <div ref="root" @click="activate" @pointerdown="startSelection"
      @pointerover="hoverPreview" @pointerout="hoverPreview" @pointerleave="emit('preview', null)" v-html="html" />
    <Teleport to="body">
      <aside v-if="concept || quote" ref="popover" class="reading-pop"
        :style="{ left: position.left + 'px', top: position.top + 'px', visibility: popoverSize.width ? 'visible' : 'hidden' }"
        @pointerdown.stop @click.stop>
        <button type="button" aria-label="关闭浮窗" @click="closePopover">×</button>
        <div v-if="concept"><b>{{ concept }}</b> · {{ terms[concept] }}</div>
        <div v-else>已选「{{ quote.slice(0, 26) }}{{ quote.length > 26 ? '…' : '' }}」</div>
        <button v-if="concept && courseId" type="button" @click="exploring = !exploring">
          {{ exploring ? '收起关联' : '知识关联' }}
        </button>
        <template v-if="canAsk">
          <button type="button" @click="ask('请换个说法解释一下。')">解释一下</button>
          <button type="button" @click="ask('请举一个具体例子。')">举个例子</button>
          <button type="button" @click="generateVisual">画图说明</button>
          <button type="button" @click="ask('我想问：')">追问</button>
        </template>
        <CourseNeighborhood v-if="exploring && courseId" :query="concept" :course-id="courseId"
          :turn-id="turnId" :can-ask="!!canAsk" @ask="askNeighborhood" />
        <p v-else-if="exploring && !courseId" class="reading-pop-note">当前会话未选择课程，暂无法展示课程知识关联。</p>
      </aside>
    </Teleport>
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
.runtime-markdown { position: relative; display: flow-root; }
.runtime-markdown :deep(button[data-term]) { display: inline; color: inherit; font: inherit; padding: 0; border: 0; border-radius: 0; border-bottom: 1px dotted var(--color-primary); background: none; cursor: help; }
.reading-pop { position: fixed; z-index: 30; width: min(380px, calc(100vw - 16px)); max-height: min(460px, calc(100dvh - 16px)); overflow: auto; box-sizing: border-box; background: var(--bg-modal); padding: 14px; box-shadow: 0 8px 26px #24132324; border: 1px solid var(--border-subtle); border-radius: 14px; font-size: 14px; }
.reading-pop > button { color: var(--color-primary); background: var(--accent-soft); padding: 6px 10px; font: 600 13px/1.6 var(--font-sans); border: 0; border-radius: 9px; cursor: pointer; margin: 0 5px 6px 0; }
.reading-pop > button:first-child { float: right; }
.reading-pop > div { margin-bottom: 8px; }
.reading-pop-note { margin: 8px 0 0; color: var(--text-secondary); font-size: 13px; }
.runtime-markdown :deep([data-replay]) {
  margin-left: 6px; padding: 2px 6px; border: none; background: none; color: var(--color-primary);
  font: 600 13px/1.7 var(--font-sans); cursor: pointer; border-radius: 6px;
}
.runtime-markdown :deep([data-replay]:hover) { background: var(--accent-soft); }
.runtime-markdown :deep([data-frame].frame-focus) { background: var(--accent-soft); box-shadow: 0 0 0 3px var(--accent-soft); }
</style>
