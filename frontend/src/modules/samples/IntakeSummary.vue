<template>
  <div class="p-intake">
    <div class="p-row">
      <strong>{{ row.code }} · {{ row.crop }}</strong>
      <button class="p-code" @click="history = true">Все отметки · {{ completed(row.marks) }}/4 ↗</button>
    </div>
    <small>{{ [row.catalog_number && 'ВИР ' + row.catalog_number, row.variety, row.registered_by, formatTime(row.created_at)].filter(Boolean).join(' · ') }}</small>
    <ul class="p-marks">
      <li v-for="stage in stages" :key="stage.id">
        <span>{{ stage.title }}</span>
        <span class="p-badge" :class="row.marks[stage.id].status">{{ statusLabels[row.marks[stage.id].status] }}</span>
      </li>
    </ul>
    <small v-if="row.extracted_on">Выделение ДНК по карточке Наццентра · {{ formatTime(row.extracted_on) }}
      <template v-if="row.extraction_method"> · {{ row.extraction_method }}</template>
    </small>
    <small v-if="row.verified_by">Сверил(а) {{ row.verified_by }} · {{ formatTime(row.verified_at) }}</small>
    <p v-if="row.notes" class="p-muted">{{ row.notes }}</p>
    <HistoryDialog v-if="history" :row="row" @close="history = false" />
  </div>
</template>
<script setup>
import { defineAsyncComponent, ref } from 'vue'
import { completed, formatTime, stages, statusLabels } from '../natcenter/stages'
const HistoryDialog = defineAsyncComponent(() => import('../natcenter/HistoryDialog.vue'))
defineProps({ row: Object })
const history = ref(false)
</script>
