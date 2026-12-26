<template>
  <dialog ref="dialog" aria-labelledby="history-title">
    <header>
      <div>
        <h2 id="history-title">История образца</h2>
        <small>{{ row.code }} · {{ row.crop }}</small>
      </div>
      <button class="close" type="button" aria-label="Закрыть" @click="dialog.close()">×</button>
    </header>
    <div class="body">
      <p v-if="row.catalog_number"><strong>ВИР {{ row.catalog_number }}</strong> · {{ row.variety }}</p>
      <p v-if="row.notes">{{ row.notes }}</p>
      <p v-if="!events" role="status">Загружаем историю…</p>
      <ol v-else>
        <li v-for="(event, i) in events" :key="i">
          <strong>{{ titles[event.stage] }} · {{ event.status === 'pending' ? 'Отметка снята' : statusLabels[event.status] }}</strong>
          <p v-if="event.worked_on && event.worked_on !== event.at?.slice(0, 10)">Дата работы — {{ formatTime(event.worked_on) }}</p>
          <p v-if="event.concentration != null">{{ valueText(event.concentration) }}</p>
          <p v-if="event.teammates?.length">Исполнители — {{ participants(event).join(', ') }}</p>
          <p v-if="event.comment">{{ event.comment }}</p>
          <small>{{ [event.actor ? 'Записал(а) ' + event.actor : '', formatTime(event.at), event.legacy ? 'Журнал качества' : ''].filter(Boolean).join(' · ') }}</small>
        </li>
        <li>
          <strong>Образец зарегистрирован</strong>
          <small>{{ [row.registered_by, formatTime(row.created_at)].filter(Boolean).join(' · ') }}</small>
        </li>
      </ol>
    </div>
  </dialog>
</template>

<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { fetchApi } from '../../services/api'
import { stages, statusLabels, valueText, formatTime, participants } from './stages'

const props = defineProps({ row: Object })
const emit = defineEmits(['close'])
const dialog = ref(null)
const events = ref(null)
const titles = Object.fromEntries(stages.map(s => [s.id, s.title]))
onMounted(async () => {
  dialog.value.addEventListener('close', () => emit('close'), { once: true })
  dialog.value.showModal()
  try {
    events.value = (await fetchApi('/api/natcenter/history/?id=' + props.row.id)).events
  } catch {
    // Ошибка отображается в приложении.
  }
})
onBeforeUnmount(() => dialog.value.close())
</script>

<style scoped>
@import './dialogs.css';
ol { margin: 0; padding: 0; list-style: none; }
li { padding: 0 0 16px 16px; position: relative; border-left: 1px solid #cbdbe2; }
li::before { content: ''; width: 9px; height: 9px; background: #0c776a; border-radius: 50%; position: absolute; top: 5px; left: -5px; }
li:last-child { padding-bottom: 0; border-color: transparent; }
small { display: block; margin-top: 4px; }
</style>
