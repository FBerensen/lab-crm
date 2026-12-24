<template>
  <StatsDialog :title="selection.title" :subtitle="subtitle" @close="$emit('close')">
    <p v-if="busy" role="status">Загружаем образцы…</p>
    <template v-if="result">
      <div ref="top" class="result-summary" role="status">Образцов — {{ number(result.total) }}</div>
      <article v-for="row in result.rows" :key="row.id">
        <div class="identity">
          <strong>{{ row.code }}</strong>
          <span>{{ [row.crop, row.variety, row.catalog_number && 'ВИР ' + row.catalog_number].filter(Boolean).join(' · ') }}</span>
        </div>
        <div class="marks">
          <div v-for="{id, title} in stages" :key="id" :class="row.marks[id].status">
            <span>{{ title }}</span>
            <strong>{{ statusLabels[row.marks[id].status] }}</strong>
            <small v-if="row.marks[id].status !== 'pending'">
              {{ participants(row.marks[id]).join(', ') }}
              {{ formatTime(row.marks[id].worked_on || row.marks[id].at) }}
            </small>
          </div>
        </div>
      </article>
      <StatsPager :result="result" :busy="busy" @change="load" />
    </template>
  </StatsDialog>
</template>
<script setup>
import { onMounted, ref, computed, nextTick } from 'vue'
import { fetchApi } from '../../services/api'
import { stages, statusLabels, participants, formatTime } from './stages'
import { number, periodLabel } from './insights'
import StatsDialog from './StatsDialog.vue'
import StatsPager from './StatsPager.vue'

const props = defineProps({ selection: Object, period: Object })
defineEmits(['close'])
const subtitle = computed(() => props.selection.filter === 'finished' ? periodLabel(props.period) : 'Состояние на сегодня')
const busy = ref(false)
const result = ref(null)
const top = ref(null)
async function load(page) {
  busy.value = true
  const query = new URLSearchParams({ ...props.period, filter: props.selection.filter, page })
  try {
    result.value = await fetchApi('/api/natcenter/stats/samples/?' + query)
    await nextTick()
    top.value?.scrollIntoView({ block: 'start' })
  } catch {
    // Ошибка отображается в общей панели приложения.
  } finally {
    busy.value = false
  }
}
onMounted(() => load(1))
</script>
<style scoped>
.result-summary { font-size: 14px; color: #435568; scroll-margin-top: 110px; }
article { margin: 18px 0 8px; }
.identity { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 14px; }
.identity span { color: #435568; font-size: 14px; }
.marks { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; margin-top: 8px; }
.marks div { display: flex; flex-direction: column; gap: 4px; background: #f1f5f9; padding: 10px; border-radius: 8px; color: #475569; font-size: 13px; }
.marks .done { background: #e6f5f1; color: #08695e; }
.marks .failed { background: #fff1e0; color: #8d400b; }
.marks small { font-size: 12px; }
@media (max-width: 620px) { .marks { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
