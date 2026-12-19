<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { fetchAbilityProfile, type AbilityMasteryItem, type AbilityProfile } from '@/api/ability'

const props = defineProps<{ courseId?: number | null }>()
const loading = ref(false)
const error = ref('')
const profile = ref<AbilityProfile | null>(null)

const dimensionOrder = ['remember', 'understand', 'operate', 'transfer', 'explain'] as const
const statusClass: Record<string, string> = {
  unseen: 'unseen',
  helped: 'helped',
  just_learned: 'just-learned',
  steady: 'steady',
}

const rows = computed(() => {
  const items = profile.value?.items ?? []
  const grouped = new Map<string, { uid: string; name: string; items: AbilityMasteryItem[] }>()
  for (const item of items) {
    const key = item.kg_node_uid
    if (!grouped.has(key)) {
      grouped.set(key, { uid: key, name: item.kg_node_name || key.slice(0, 8), items: [] })
    }
    grouped.get(key)!.items.push(item)
  }
  return [...grouped.values()].map(group => ({
    ...group,
    items: [...group.items].sort(
      (a, b) => dimensionOrder.indexOf(a.dimension) - dimensionOrder.indexOf(b.dimension),
    ),
  }))
})

async function load() {
  if (!props.courseId) {
    profile.value = null
    return
  }
  loading.value = true
  error.value = ''
  try {
    profile.value = await fetchAbilityProfile(props.courseId)
  } catch (e: any) {
    error.value = e?.response?.data?.detail || '能力格读取失败'
  } finally {
    loading.value = false
  }
}

watch(() => props.courseId, () => { void load() })
onMounted(() => { void load() })
</script>

<template>
  <section class="aly-panel ability-panel" aria-label="五格能力只读视图">
    <header class="ability-head">
      <div>
        <p class="eyebrow mono">能力剖面 · 只读</p>
        <h3>五个能力格</h3>
        <p class="ability-sub">
          记得住 / 看得懂·推得出 / 做得出 / 换个新题还会 / 讲得清。
          由真实作答、操作、回忆与讲解验证程序判定，不是教师审校，也不替代掌握度账本。
        </p>
      </div>
      <button class="aly-btn-ghost" type="button" :disabled="loading" @click="load">
        {{ loading ? '读取中…' : '刷新能力格' }}
      </button>
    </header>

    <p v-if="error" class="ability-error" role="alert">{{ error }}</p>
    <p v-else-if="!profile || !rows.length" class="ability-empty">
      {{ loading ? '正在读取能力格…' : '还没有可展示的能力格证据；完成练习、操作或复习后会按适用格出现。' }}
    </p>
    <div v-else class="ability-grid">
      <article v-for="row in rows" :key="row.uid" class="ability-node">
        <h4>{{ row.name }}</h4>
        <div class="ability-cells">
          <div
            v-for="item in row.items"
            :key="item.dimension"
            class="ability-cell"
            :class="statusClass[item.status] || 'unseen'"
            :title="`${item.basis}${item.last_evidence_at ? `；最近 ${item.last_evidence_at}` : ''}`"
          >
            <span class="cell-label">{{ item.dimension_label }}</span>
            <strong class="cell-status">{{ item.status_label }}</strong>
            <small class="cell-count mono">
              独立 {{ item.independent_count }} · 受助 {{ item.helped_count }} · 证据 {{ item.evidence_count }}
            </small>
          </div>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped lang="scss">
.ability-panel { padding: 18px; display: grid; gap: 14px; }
.ability-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.ability-head h3 { margin: 4px 0; font-size: 15px; color: var(--text-primary); }
.ability-sub { margin: 0; font-size: 11px; line-height: 1.65; color: var(--text-tertiary); max-width: 720px; }
.ability-empty, .ability-error { margin: 0; font-size: 12px; color: var(--text-secondary); }
.ability-error { color: var(--color-danger, #c44); }
.ability-grid { display: grid; gap: 10px; }
.ability-node { border: 1px solid var(--bg-divider); border-radius: 10px; padding: 10px 12px; background: var(--bg-content); }
.ability-node h4 { margin: 0 0 8px; font-size: 12px; color: var(--text-primary); }
.ability-cells { display: grid; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); gap: 8px; }
.ability-cell { display: grid; gap: 3px; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--bg-divider); background: var(--bg-secondary); }
.ability-cell .cell-label { font-size: 11px; color: var(--text-secondary); }
.ability-cell .cell-status { font-size: 13px; color: var(--text-primary); }
.ability-cell .cell-count { font-size: 10px; color: var(--text-tertiary); }
.ability-cell.helped { border-color: var(--accent-border); background: var(--accent-soft); }
.ability-cell.just-learned { border-color: var(--color-primary); }
.ability-cell.steady { border-color: var(--color-success, #2a8); background: color-mix(in srgb, var(--color-success, #2a8) 12%, transparent); }
.ability-cell.unseen { opacity: .72; }
</style>
