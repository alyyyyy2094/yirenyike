<script setup lang="ts">
import type { AgentArtsTableVisual } from '@/api/agentarts'

defineProps<{ visual: AgentArtsTableVisual }>()
</script>

<template>
  <figure class="agentarts-table" :aria-label="visual.label || '表格图'">
    <figcaption v-if="visual.label" class="table-label">{{ visual.label }}</figcaption>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th scope="col"></th>
            <th v-for="(header, index) in visual.headers" :key="index" scope="col">{{ header }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, rowIndex) in visual.rows" :key="rowIndex">
            <th scope="row">{{ row.label }}</th>
            <td
              v-for="(cell, cellIndex) in row.cells"
              :key="cellIndex"
              :class="{ active: cell.active }"
            >
              {{ cell.value || ' ' }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="visual.caption" class="table-caption">{{ visual.caption }}</p>
  </figure>
</template>

<style scoped>
.agentarts-table {
  margin: 10px 0 0;
  padding: 12px 10px 8px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-primary);
}
.table-label {
  margin: 0 0 8px;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 750;
  letter-spacing: .06em;
}
.table-scroll { overflow-x: auto; }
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
  font-weight: 500;
}
thead th {
  color: var(--text-tertiary);
  font-size: 10px;
  font-weight: 750;
}
tbody th {
  color: var(--text-primary);
  font-weight: 700;
  text-align: left;
}
td.active {
  background: var(--accent-soft);
  color: var(--color-primary);
  font-weight: 750;
}
.table-caption {
  margin: 8px 0 0;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
}
</style>
