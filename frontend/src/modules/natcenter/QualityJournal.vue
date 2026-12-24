<template>
  <section class="journal">
    <header>
      <h2>Качество и хранение</h2>
      <a class="primary" :href="adminPath + 'add/'">Добавить запись о выделении</a>
    </header>

    <div class="card">
      <form role="search" @submit.prevent="search">
        <label>Поиск по журналу
          <input v-model="query" type="search" :disabled="loading"
                 placeholder="Культура, образец, место или блок хранения" />
        </label>
        <label>Статус качества
          <select v-model="status" :disabled="loading" @change="search">
            <option value="">Все статусы</option>
            <option v-for="item in result.statuses" :key="item.value" :value="item.value">
              {{ item.label }}
            </option>
          </select>
        </label>
        <button class="primary" type="submit" :disabled="loading">Найти</button>
        <button type="button" :disabled="loading || !(query || status || appliedQuery)" @click="reset">
          Сбросить
        </button>
      </form>

      <div class="summary">
        <span role="status">{{ loading ? 'Загрузка…' : 'Записей в журнале — ' + result.total }}</span>
        <nav v-if="result.pages > 1" aria-label="Страницы журнала">
          <button :disabled="loading || result.page <= 1" @click="load(result.page - 1)">Назад</button>
          <span>{{ result.page }} из {{ result.pages }}</span>
          <button :disabled="loading || result.page >= result.pages" @click="load(result.page + 1)">Далее</button>
        </nav>
      </div>

      <table v-if="result.batches.length" aria-label="Журнал Наццентра" :aria-busy="loading">
        <thead>
          <tr>
            <th>Образец</th>
            <th>Выделение</th>
            <th>Качество ДНК</th>
            <th>Аликвоты и хранение</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="batch in result.batches" :key="batch.id">
            <td>
              <a :href="adminPath + batch.id + '/change/'">{{ batch.sample }}</a>
              <div>{{ batch.crop }}</div>
              <div v-if="batch.catalog_number">ВИР {{ batch.catalog_number }} · {{ batch.variety }}</div>
              <details v-if="batch.notes">
                <summary>Примечания</summary>
                <div class="notes">{{ batch.notes }}</div>
              </details>
            </td>
            <td>
              <time :datetime="batch.extracted_on">{{ batch.extracted_on.split('-').reverse().join('.') }}</time>
              <div>{{ batch.extracted_by }}</div>
              <div class="muted">Метод — {{ batch.extraction_method }}</div>
            </td>
            <td>
              <span class="badge" :class="batch.qc_status">{{ batch.qc_status_label }}</span>
              <div>ДНК, нг/мкл — {{ batch.concentration_ng_ul }}</div>
              <div>А260/А280 — {{ batch.ratio_260_280 }}</div>
              <div>А260/А230 — {{ batch.ratio_260_230 }}</div>
            </td>
            <td>
              <div v-for="item in batch.aliquots" :key="item.id" class="aliquot">
                <strong>{{ item.label }}</strong> · {{ item.volume_ul }} мкл
                <span v-if="item.concentration_ng_ul !== '—'"> · {{ item.concentration_ng_ul }} нг/мкл</span>
                <div>Место — {{ item.storage_place }}</div>
                <div v-if="item.source_block !== '—'">Блок — {{ item.source_block }}</div>
                <div v-if="item.well_position !== '—'">Позиция — {{ item.well_position }}</div>
              </div>
              <span v-if="!batch.aliquots.length" class="muted">Аликвот нет</span>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else-if="!loading" class="empty">
        {{ appliedQuery || status ? 'По заданным условиям записей нет.' : 'В журнале пока нет записей.' }}
      </p>
    </div>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { fetchApi, session } from '../../services/api'

const adminPath = computed(() => session.value.admin_url + 'lab/natcenterbatch/')
const result = ref({ batches: [], statuses: [], page: 1, pages: 1, total: 0 })
const loading = ref(false)
const query = ref('')
const appliedQuery = ref('')
const status = ref('')

async function load(page) {
  loading.value = true
  const params = new URLSearchParams({ q: appliedQuery.value, status: status.value, page })
  try {
    result.value = await fetchApi('/api/natcenter/?' + params)
  } catch {
    // Ошибка и повторная загрузка отображаются в общей панели приложения.
  } finally {
    loading.value = false
  }
}

function search() {
  appliedQuery.value = query.value.trim()
  load(1)
}

function reset() {
  query.value = ''
  status.value = ''
  search()
}

onMounted(search)
</script>

<style scoped>
header, .summary, nav { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
header, .summary { justify-content: space-between; }
header { margin-bottom: 24px; }
.journal h2 { margin: 0; }
form { display: grid; grid-template-columns: minmax(0, 1fr) minmax(170px, 26%) auto auto; align-items: end; gap: 12px; }
label { display: grid; gap: 6px; min-width: 0; font-size: 13px; font-weight: 600; }
input, select, button:not(.primary) {
  min-width: 0; box-sizing: border-box; height: 42px; padding: 8px 10px;
  font: inherit; font-size: 14px; font-weight: 400; color: #102537; background: white;
  border: 1px solid #bacbd4; border-radius: 8px;
}
button { cursor: pointer; }
button.primary { height: 42px; }
button:not(.primary):enabled:hover { background: #edf4f6; }
button:disabled { cursor: default; opacity: .55; }
.summary { margin: 20px 0 12px; color: #475569; font-size: 14px; }
nav button:not(.primary) { height: 34px; }
table { table-layout: fixed; }
th:first-child { width: 16%; }
th:nth-child(2) { width: 19%; }
th:nth-child(3) { width: 25%; }
td { vertical-align: top; overflow-wrap: anywhere; line-height: 1.6; font-variant-numeric: tabular-nums; }
td a, summary { color: #08695e; font-weight: 600; cursor: pointer; }
.muted, .notes, .empty { color: #526576; }
.notes { white-space: pre-wrap; }
.badge { background: #e3eef8; color: #224e75; margin-bottom: 4px; border-radius: 6px; }
.passed { background: #dcf5ea; color: #09574f; }
.needs_cleanup, .re_extract { background: #fff1d8; color: #824300; }
.aliquot + .aliquot { margin-top: 8px; border-top: 1px dashed #cbd5e1; padding-top: 8px; }
.empty { text-align: center; padding: 20px; background: #f8fafc; border-radius: 8px; }
@media (max-width: 1080px) {
  form, tr { grid-template-columns: 1fr 1fr; }
  table, tbody { display: block; }
  thead { display: none; }
  tr { display: grid; gap: 12px; border-top: 1px solid #d5e0e5; padding: 16px 0; }
  td { border: 0; padding: 0; }
}
@media (max-width: 580px) {
  label { grid-column: 1 / -1; }
  tr { grid-template-columns: 1fr; }
}
</style>
