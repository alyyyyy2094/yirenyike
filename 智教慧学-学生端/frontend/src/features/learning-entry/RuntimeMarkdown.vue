<script setup lang="ts">
import { computed } from 'vue'
import { Marked, Renderer } from 'marked'
import { renderKatex } from '@/utils/mathRender'
import { stripInternalLabels } from './runtimeChat'

const props = defineProps<{ text: string }>()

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
  return template.innerHTML
})
</script>

<template>
  <div class="runtime-markdown" v-html="html" />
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
.runtime-markdown :deep(:not(pre) > code) { padding: 2px 6px; border-radius: 5px; background: var(--bg-content); font-size: .92em; }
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
</style>
