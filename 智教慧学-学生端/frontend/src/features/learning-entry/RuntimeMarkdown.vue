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
  return template.innerHTML
})
</script>

<template>
  <div class="runtime-markdown" v-html="html" />
</template>

<style scoped>
.runtime-markdown { font-size: 15px; line-height: 1.75; overflow-wrap: anywhere; }
.runtime-markdown :deep(p) { margin: 0 0 .75em; }
.runtime-markdown :deep(:last-child) { margin-bottom: 0; }
.runtime-markdown :deep(h1), .runtime-markdown :deep(h2), .runtime-markdown :deep(h3) {
  font-size: 1.08em; line-height: 1.45; margin: 1em 0 .45em; font-weight: 650;
}
.runtime-markdown :deep(ol), .runtime-markdown :deep(ul) { padding-inline-start: 1.5em; margin: .5em 0 .8em; }
.runtime-markdown :deep(pre), .runtime-markdown :deep(.katex-display), .runtime-markdown :deep(table) {
  overflow-x: auto; max-width: 100%;
}
.runtime-markdown :deep(pre) { background: var(--bg-container); border-radius: 8px; padding: .75em; }
.runtime-markdown :deep(table) { display: block; border-collapse: collapse; }
.runtime-markdown :deep(td), .runtime-markdown :deep(th) { padding: .25em .55em; border: 1px solid var(--bg-divider); }
</style>
