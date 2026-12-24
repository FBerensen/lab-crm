<template>
  <dialog ref="dialog" aria-labelledby="personal-title" @close="emit('close')">
    <header>
      <div>
        <h2 id="personal-title">Мои отметки</h2>
        <small>Мои записи и участие в командах за день</small>
      </div>
      <button class="close" type="button" aria-label="Закрыть" @click="dialog.close()">×</button>
    </header>
    <div class="filters">
      <label>Дата
        <input type="date" :value="data?.date" :disabled="loading"
               @change="load($event.target.value)" />
      </label>
      <button type="button" :disabled="loading" @click="load()">Сегодня</button>
      <small v-if="data">Часовой пояс · {{ data.timezone }}</small>
    </div>
    <div class="body" :aria-busy="loading">
      <p v-if="loading" role="status">Загружаем отметки…</p>
      <template v-else-if="data">
        <div class="day" :class="{ credited: data.credited }" role="status">
          <strong>{{ data.credited ? 'Рабочий день уже учтён' : 'За эту дату рабочий день пока не учтён' }}</strong>
          <div v-if="data.volumes.length" class="volumes">
            <p v-for="entry in data.volumes" :key="entry.id">
              {{ titles[entry.stage] }} · {{ entry.quantity }} шт. · автор записи — {{ entry.actor }}
            </p>
            <small v-if="data.more_volumes">Остальные записи доступны в разделе «Объём работ».</small>
          </div>
        </div>
        <template v-if="data.total">
          <small>Отметок в карточках за день — {{ data.total }}</small>
          <ol>
            <li v-for="row in data.rows" :key="row.id">
              <time :datetime="row.at">{{ row.at.slice(0, 10) === data.date ? row.at.slice(11, 16) : formatTime(row.at) }}</time>
              <div>
                <strong>{{ row.code }}</strong> · {{ row.crop }}
                <small v-if="row.catalog_number || row.variety" class="passport">
                  <span v-if="row.catalog_number">№ кат. ВИР {{ row.catalog_number }}</span>
                  <span v-if="row.variety">Сорт {{ row.variety }}</span>
                </small>
                <p>{{ titles[row.stage] }} ·
                  <b :class="row.status">{{ row.status === 'pending' ? 'Отметка снята' : statusLabels[row.status] }}</b>
                  <span v-if="row.concentration != null"> · {{ valueText(row.concentration) }}</span>
                </p>
                <small v-if="row.teammates.length" class="team">
                  {{ participants(row).length > 1 ? 'Команда' : 'Исполнитель' }} · {{ participants(row).join(', ') }}<br>
                  Автор отметки · {{ row.actor }}
                </small>
                <p v-if="row.comment" class="comment">{{ row.comment }}</p>
                <small v-if="!row.current">Есть более поздняя отметка</small>
              </div>
            </li>
          </ol>
        </template>
      </template>
    </div>
    <footer v-if="data && data.pages > 1">
      <button type="button" :disabled="loading || data.page === 1" @click="load(data.date, data.page - 1)">Назад</button>
      <span>{{ data.page }} из {{ data.pages }}</span>
      <button type="button" :disabled="loading || data.page === data.pages" @click="load(data.date, data.page + 1)">Далее</button>
    </footer>
  </dialog>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { fetchApi } from '../../services/api'
import { stages, statusLabels, valueText, participants, formatTime } from './stages'

const emit = defineEmits(['close'])
const dialog = ref(null)
const data = ref(null)
const loading = ref(false)
const titles = Object.fromEntries(stages.map(stage => [stage.id, stage.title]))

async function load(date = '', page = 1) {
  loading.value = true
  const params = new URLSearchParams({ page })
  if (date) params.set('date', date)
  try {
    data.value = await fetchApi('/api/natcenter/personal/?' + params)
  } catch {
    // Общая панель приложения позволяет повторить запрос.
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  dialog.value.showModal()
  load()
})
onBeforeUnmount(() => dialog.value.close())
</script>

<style scoped>
@import './dialogs.css';
dialog[open] { display: flex; flex-direction: column; width: min(600px, calc(100vw - 32px)); }
.filters, .filters label { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.filters { padding: 14px 20px; border-bottom: 1px solid #e1e9ee; font-size: 14px; }
.filters small { margin-left: auto; }
.filters input { padding: 7px; color: #102537; background: white; border: 1px solid #bacbd4; border-radius: 8px; font: inherit; }
.filters button { padding: 8px 10px; }
.day { border-radius: 10px; padding: 14px; background: #edf4f6; color: #435568; margin-bottom: 14px; }
.credited { color: #09574f; background: #e7f7f1; }
.volumes p { margin: 6px 0 0; }
.body { overflow-y: auto; overscroll-behavior: contain; font-size: 14px; }
ol { margin: 0; padding: 0; list-style: none; }
li { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 14px; padding: 14px 0; }
li + li { border-top: 1px solid #e1e9ee; }
li:last-child { padding-bottom: 0; }
time { font-variant-numeric: tabular-nums; color: #526576; }
.passport { display: flex; flex-wrap: wrap; gap: 0 12px; margin-top: 4px; }
li p { margin: 4px 0 0; }
.done { color: #08695e; }
.failed { color: #903e11; }
.team { display: block; margin-top: 4px; line-height: 1.5; }
.comment { color: #334155; }
footer { margin: 0; padding: 12px 20px; border-top: 1px solid #e1e9ee; font-size: 14px; }
@media (max-width: 520px) {
  .filters small { width: 100%; }
  .filters { padding: 12px; }
  .body { padding: 14px; }
  footer { justify-content: center; padding: 10px; }
}
</style>
