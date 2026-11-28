<script setup lang="ts">
defineProps<{ values: string[]; label?: string; activeIndex?: number }>()
</script>

<template>
  <figure class="linked-list" :aria-label="label || '单链表'">
    <div class="list-head">head</div>
    <span class="arrow">→</span>
    <template v-for="(value, index) in values" :key="index">
      <div class="node" :class="{ active: index === activeIndex }">
        <span class="node-value">{{ value }}</span>
        <span class="node-next">next</span>
      </div>
      <span class="arrow">→</span>
    </template>
    <div class="nil">NULL</div>
  </figure>
</template>

<style scoped>
.linked-list { display: flex; align-items: center; gap: 3px; overflow-x: auto; margin: 0; padding: 8px 4px; }
.list-head, .nil { flex: none; padding: 6px 8px; border: 1px dashed var(--bg-divider); border-radius: 7px; color: var(--text-secondary); font-size: 11px; }
.node { display: grid; grid-template-columns: 1fr auto; flex: none; min-width: 54px; border: 1px solid var(--bg-divider); border-radius: 7px; overflow: hidden; }
.node.active { border-color: var(--color-primary); }
.node-value { display: grid; place-items: center; min-height: 38px; padding: 4px 8px; background: var(--bg-secondary); font-size: 12px; font-weight: 600; }
.node-next { display: grid; place-items: center; padding: 2px 5px; border-left: 1px solid var(--bg-divider); color: var(--text-tertiary); font-size: 9px; }
.arrow { flex: none; color: var(--text-tertiary); font-size: 16px; }
</style>
