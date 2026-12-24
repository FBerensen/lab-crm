<template>
  <section class="center">
    <header>
      <h1>Наццентр</h1>
      <div v-if="tab === 'samples'" class="actions">
        <button v-if="data.supervisor" @click="mode = 'catalog'">Справочник ВИР</button>
        <button @click="mode = 'import'">Импорт таблицы</button>
        <button class="primary" @click="mode = 'manual'">+ Добавить образец</button>
      </div>
    </header>
    <nav aria-label="Журналы Наццентра">
      <button :aria-pressed="tab === 'samples'" @click="tab = 'samples'">Образцы</button>
      <button :aria-pressed="tab === 'totals'" @click="tab = 'totals'">Объём работ</button>
      <button @click="personal = true">Мои отметки</button>
      <button v-if="data.supervisor" :aria-pressed="tab === 'stats'" @click="tab = 'stats'">Статистика</button>
      <button v-if="!session.natcenter_only" :aria-pressed="tab === 'quality'" @click="tab = 'quality'">Качество и хранение</button>
    </nav>
    <PersonalDialog v-if="personal" @close="personal = false" />
    <QualityJournal v-if="tab === 'quality'" />
    <WorkTotals v-else-if="tab === 'totals'" :supervisor="data.supervisor" />
    <StatisticsView v-else-if="tab === 'stats' && data.supervisor" />
    <template v-else>
      <p v-if="data.catalog_ready === false" class="setup">
        Для сверки образцов {{ data.supervisor ? 'загрузите утверждённый список через «Справочник ВИР»' : 'нужен справочник ВИР от руководителя' }}.
        Общий объём работ можно записать сразу.
      </p>
      <div class="metrics" aria-label="Сводка по найденным образцам">
        <button v-for="item in filters" :key="item.id" :aria-pressed="filter === item.id"
                :disabled="loading" @click="select(item.id)">
          <span>{{ item.label }}</span>
          <strong :class="item.id">{{ data.counts[item.id] ?? '—' }}</strong>
        </button>
      </div>
      <div class="card">
        <form role="search" @submit.prevent="search">
          <label>Поиск по образцам
            <input v-model="query" type="search" maxlength="120" :disabled="loading" placeholder="Код, культура, сорт или полный № ВИР" />
          </label>
          <label>Показать
            <select :value="filter" :disabled="loading" @change="select($event.target.value)">
              <option v-for="item in filters" :key="item.id" :value="item.id">{{ item.label }}</option>
              <option v-for="stage in stages" :key="stage.id" :value="stage.id">
                {{ stage.filter }} · {{ data.counts[stage.id] ?? '—' }}
              </option>
              <option value="unverified">Без сверки ВИР · {{ data.counts.unverified ?? '—' }}</option>
            </select>
          </label>
          <button type="submit" class="primary" :disabled="loading">Найти</button>
          <button type="button" :disabled="loading || !(query || applied || filter !== 'all')" @click="reset()">Сбросить</button>
        </form>
        <div class="summary">
          <span role="status">{{ loading ? 'Загрузка…' : 'Найдено образцов — ' + data.total }}</span>
          <span v-if="notice" role="status" class="notice">{{ notice }}</span>
          <div class="actions">
            <template v-if="data.pages > 1">
              <button :disabled="loading || data.page === 1" @click="load(data.page - 1)">Назад</button>
              {{ data.page }} из {{ data.pages }}
              <button :disabled="loading || data.page >= data.pages" @click="load(data.page + 1)">Далее</button>
            </template>
            <button :disabled="loading" @click="load(data.page)">Обновить</button>
          </div>
        </div>
        <table v-if="data.rows.length" :aria-busy="loading" aria-label="Этапы работы с образцами">
          <thead>
            <tr>
              <th>Образец</th>
              <th v-for="stage in stages" :key="stage.id">{{ stage.title }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in data.rows" :key="row.id">
              <td class="sample">
                <strong>{{ row.code }}</strong>
                <span>{{ row.crop }}<template v-if="row.variety"> · {{ row.variety }}</template></span>
                <span v-if="row.catalog_number" class="vir">ВИР {{ row.catalog_number }}</span>
                <button v-else-if="data.supervisor" class="history" @click="verify(row)">Сверить № ВИР</button>
                <span v-else class="unverified">Нужна сверка ВИР</span>
                <details v-if="row.notes">
                  <summary>Примечание</summary>
                  <div>{{ row.notes }}</div>
                </details>
                <button class="history" @click="history = row">История · {{ completed(row.marks) }}/4</button>
              </td>
              <td v-for="stage in stages" :key="stage.id">
                <span class="mobile-title">{{ stage.title }}</span>
                <button class="mark" :class="row.marks[stage.id].status" :disabled="loading || (!row.catalog_number && !row.marks[stage.id].legacy)"
                        :aria-label="[row.code, stage.title, statusLabels[row.marks[stage.id].status]].join(' · ')"
                        @click="editing = { row, stage }">
                  <strong>{{ statusLabels[row.marks[stage.id].status] }}</strong>
                  <span v-if="row.marks[stage.id].concentration != null">{{ valueText(row.marks[stage.id].concentration) }}</span>
                  <span v-if="row.marks[stage.id].actor">{{ participants(row.marks[stage.id]).join(', ') }}</span>
                  <small v-if="row.marks[stage.id].at">{{ formatTime(row.marks[stage.id].at) }}</small>
                  <small v-if="row.marks[stage.id].legacy">Из журнала качества</small>
                  <span v-else-if="row.catalog_number && row.marks[stage.id].status === 'pending'">+ Отметить</span>
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-else-if="!loading" class="empty">
          <template v-if="applied || filter !== 'all'">Подходящих образцов нет. Измените условия поиска или сбросьте фильтр.</template>
          <template v-else>В журнале пока пусто. Добавьте первый образец вручную или загрузите таблицу.</template>
        </div>
      </div>
      <AddSamplesDialog v-if="mode" :mode="mode" :row="verifying" @close="closeAdd" @created="created" />
      <StageDialog v-if="editing" v-bind="editing" @close="editing = null" @refresh="refresh" />
      <HistoryDialog v-if="history" :row="history" @close="history = null" />
    </template>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { session, fetchApi } from '../../services/api'
import { stages, formatTime, statusLabels, valueText, completed, participants } from './stages'
import AddSamplesDialog from './AddSamplesDialog.vue'
import StageDialog from './StageDialog.vue'
import HistoryDialog from './HistoryDialog.vue'
import PersonalDialog from './PersonalDialog.vue'
import StatisticsView from './StatisticsView.vue'
import WorkTotals from './WorkTotals.vue'
import QualityJournal from './QualityJournal.vue'

const filters = [
  { id: 'all', label: 'Все образцы' },
  { id: 'unfinished', label: 'В работе' },
  { id: 'failed', label: 'Не удалось' },
  { id: 'complete', label: 'Завершены' }
]
const data = ref({ rows: [], counts: {}, page: 1, pages: 1, total: 0 })
const filter = ref('all')
const query = ref('')
const applied = ref('')
const loading = ref(false)
const route = useRoute()
const tab = ref(route.query.tab === 'stats' && session.value?.natcenter_supervisor ? 'stats' : 'samples')
const personal = ref(false)
const verifying = ref(null)
const history = ref(null)
const editing = ref(null)
const mode = ref('')
const notice = ref('')
let latest = 0

async function load(page, message = '') {
  const request = ++latest
  loading.value = true
  notice.value = message
  const params = new URLSearchParams({ q: applied.value, filter: filter.value, page })
  try {
    const result = await fetchApi('/api/natcenter/samples/?' + params)
    if (request === latest) data.value = result
  } catch {
    // Общая панель приложения позволяет повторить запрос.
  } finally {
    if (request === latest) loading.value = false
  }
}

function search() {
  applied.value = query.value.trim()
  load(1)
}

function select(id) {
  filter.value = id
  search()
}

function reset(message = '') {
  query.value = applied.value = ''
  filter.value = 'all'
  load(1, message)
}

function verify(row) {
  verifying.value = row
  mode.value = 'verify'
}

function closeAdd() {
  verifying.value = null
  mode.value = ''
}

function created(result) {
  const catalog = mode.value === 'catalog'
  closeAdd()
  if (result.verified) return load(data.value.page, 'Номер ВИР подтверждён')
  const label = catalog ? 'Добавлено в справочник' : 'Добавлено образцов'
  reset(label + ' — ' + result.created + (result.skipped ? ' · Пропущено — ' + result.skipped : ''))
}

function refresh(message) {
  editing.value = null
  load(data.value.page, message)
}

onMounted(search)
</script>

<style scoped>
header, nav, .actions, .summary { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
header, .summary { justify-content: space-between; }
header, nav, .metrics { margin-bottom: 20px; }
header h1 { margin: 0; }
button, select, input { box-sizing: border-box; min-width: 0; font: inherit; font-size: 14px; }
button:not(.primary), select, input {
  color: #102537; background: white; border: 1px solid #bacbd4; border-radius: 8px; padding: 11px 12px;
}
button { cursor: pointer; }
button:disabled { opacity: .6; cursor: default; }
button:not(.primary):enabled:hover { background: #edf6f6; border-color: #31867c; }
nav { border-bottom: 1px solid #d5e0e5; }
nav button:not(.primary) { border: 0; border-radius: 0; border-bottom: 3px solid transparent; background: none; }
nav button[aria-pressed=true]:not(.primary) { border-color: #08695e; color: #08695e; font-weight: 600; }
.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.metrics button:not(.primary) {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; text-align: left;
  border: 1px solid #dce5eb; border-radius: 12px; gap: 4px; padding: 14px 18px; color: #435568;
}
.metrics button[aria-pressed=true]:not(.primary) { border-color: #08695e; box-shadow: inset 0 0 0 1px #08695e; color: #08695e; }
.metrics strong { font-size: 24px; }
.metrics .failed { color: #a34120; }
.metrics .complete, .notice { color: #08695e; }
form { display: grid; grid-template-columns: minmax(0, 1fr) minmax(245px, 30%) auto auto; align-items: end; gap: 12px; }
label { font-size: 13px; font-weight: 600; display: grid; gap: 6px; min-width: 0; }
form input, form select, form button { height: 42px; font-weight: 400; }
.summary { font-size: 14px; color: #526576; margin: 18px 0 10px; overflow-wrap: anywhere; }
.summary button:not(.primary) { padding: 6px 10px; }
table { table-layout: fixed; }
th, td { padding: 10px 6px; overflow-wrap: anywhere; }
th { font-size: 13px; }
.sample > strong, .sample > span { display: block; margin-bottom: 3px; }
.setup { background: #e4f2f7; color: #224e75; border-radius: 10px; padding: 14px; font-size: 14px; line-height: 1.5; }
.vir { font-size: 13px; color: #435568; font-variant-numeric: tabular-nums; }
.unverified { color: #903e11; font-size: 13px; }
details { font-size: 13px; }
details div { white-space: pre-wrap; }
summary { color: #475569; cursor: pointer; }
.sample button.history { color: #08695e; border: 0; padding: 4px 0; font-size: 13px; font-weight: 600; }
button.mark {
  width: 100%; min-height: 78px; display: grid; gap: 3px; align-content: center; text-align: left;
  padding: 10px; border: 1px dashed #c7d4da; background: #f9fbfc; color: #516576; font-size: 13px;
}
.mark small { font-size: 12px; }
.mark.pending span { color: #08695e; }
button.mark.done { border: 1px solid #ccebe2; background: #e7f7f1; color: #09574f; }
button.mark.failed { border: 1px solid #f3d9ba; background: #fff3e4; color: #903e11; }
button.mark:enabled:hover { box-shadow: 0 0 0 1px #31867c; }
.empty { padding: 26px; border-radius: 8px; background: #f8fafc; color: #526576; text-align: center; }
.mobile-title { display: none; }
@media (max-width: 1120px) {
  table, tbody { display: block; }
  thead { display: none; }
  tr { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; padding: 16px 0; border-top: 1px solid #d5e0e5; }
  td { padding: 0; border: 0; }
  .sample { grid-column: 1 / -1; }
  .mobile-title { display: block; font-size: 13px; font-weight: 600; margin-bottom: 5px; }
  form { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 930px) {
  .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .metrics button:not(.primary) { padding: 10px; }
}
@media (max-width: 580px) {
  form label { grid-column: 1 / -1; }
  header .actions { width: 100%; display: grid; grid-template-columns: 1fr 1fr; align-items: stretch; }
  header button.primary { padding: 10px; }
  header .actions button:nth-last-child(3) { grid-column: 1 / -1; }
  nav { gap: 0; }
  nav button:not(.primary) { padding: 9px 7px; font-size: 13px; }
  button.mark { padding: 7px; }
  .mobile-title, .mark small { font-size: 12px; }
}
</style>
