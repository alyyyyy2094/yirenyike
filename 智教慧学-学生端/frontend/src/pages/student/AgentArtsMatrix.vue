<script setup lang="ts">
import { computed } from 'vue'
import type { AgentArtsMatrixVisual } from '@/api/agentarts'

const props = defineProps<{ visual: AgentArtsMatrixVisual }>()

const grid = computed(() => {
  const values = new Map<string, string>()
  for (const cell of props.visual.cells) values.set(`${cell.row}:${cell.col}`, cell.value)
  return values
})

const rowIndexes = computed(() => Array.from({ length: props.visual.row_count }, (_, index) => index))
const colIndexes = computed(() => Array.from({ length: props.visual.col_count }, (_, index) => index))

function valueAt(row: number, col: number): string {
  return grid.value.get(`${row}:${col}`) ?? ''
}
</script>

<template>
  <figure class="agentarts-matrix" :aria-label="visual.label || '矩阵'">
    <figcaption v-if="visual.label" class="matrix-label">{{ visual.label }}</figcaption>
    <div class="matrix-scroll">
      <table>
        <thead>
          <tr>
            <th scope="col"></th>
            <th v-for="col in colIndexes" :key="col" scope="col">{{ col }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rowIndexes" :key="row">
            <th scope="row">{{ row }}</th>
            <td
              v-for="col in colIndexes"
              :key="col"
              :class="{ filled: valueAt(row, col) !== '' }"
            >
              {{ valueAt(row, col) || '0' }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="visual.caption" class="matrix-caption">{{ visual.caption }}</p>
  </figure>
</template>

<style scoped>
.agentarts-matrix {
  margin: 0;
  padding: 12px 10px 8px;
  overflow-x: auto;
}
.matrix-label {
  margin: 0 0 8px;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 750;
  letter-spacing: .06em;
}
.matrix-scroll { overflow-x: auto; }
table {
  border-collapse: collapse;
  min-width: max-content;
  font-size: 12px;
}
th,
td {
  min-width: 34px;
  padding: 5px 7px;
  border: 1px solid var(--bg-divider);
  text-align: center;
  color: var(--text-secondary);
}
thead th,
tbody th {
  color: var(--text-tertiary);
  font-size: 10px;
  font-weight: 750;
}
td { background: var(--bg-secondary); }
td.filled {
  background: var(--accent-soft);
  color: var(--color-primary);
  font-weight: 750;
}
.matrix-caption {
  margin: 8px 0 0;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
}
</style>
