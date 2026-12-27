<template>
  <section class="warehouse" aria-labelledby="stock-heading">
    <h1 id="stock-heading">Склад и хранение</h1>
    <div class="filters" role="group" aria-label="Фильтр по состоянию партий">
      <button v-for="item in filters" :key="item.id" type="button" :aria-pressed="state === item.id"
              :class="item.id" @click="show(item.id, query.trim())">
        <span>{{ item.label }}</span>
        <strong>{{ summary?.[item.key] ?? '—' }}</strong>
      </button>
    </div>

    <div class="card">
      <form role="search" aria-label="Поиск по складу" @submit.prevent="show(state, query.trim())">
        <label>Поиск по складу
          <input v-model="query" type="search" maxlength="240" placeholder="Код партии или наименование" />
        </label>
        <button class="primary" :disabled="busy">Найти</button>
        <button class="secondary" type="button" @click="show('all', '')">Сбросить</button>
      </form>
      <p v-if="error" class="error" role="alert">
        {{ error }} <button type="button" class="secondary" @click="load">Повторить</button>
      </p>
      <header ref="heading" tabindex="-1">
        <h2>Партии <small role="status" aria-atomic="true">{{ status }}</small></h2>
        <nav v-if="result?.pages > 1" aria-label="Страницы партий">
          <button type="button" class="secondary" :disabled="busy || result.page <= 1"
                  @click="page(result.page - 1)">Назад</button>
          <span>{{ result.page }} из {{ result.pages }}</span>
          <button type="button" class="secondary" :disabled="busy || result.page >= result.pages"
                  @click="page(result.page + 1)">Далее</button>
        </nav>
      </header>

      <div :aria-busy="busy">
        <p v-if="result && !result.total && !busy" class="empty">
          {{ summary.total ? 'Совпадений нет. Измените запрос или сбросьте фильтр.' : 'Партий на складе пока нет.' }}
        </p>
        <table v-if="result?.lots.length" aria-label="Остатки по партиям">
          <thead>
            <tr>
              <th scope="col">Код</th>
              <th scope="col">Наименование</th>
              <th scope="col">Категория</th>
              <th scope="col" class="qty">Остаток</th>
              <th scope="col" class="qty">Резерв</th>
              <th scope="col" class="qty">Свободно</th>
              <th scope="col">Место хранения</th>
              <th scope="col">Годен до</th>
              <th scope="col">Допуск</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="lot in result.lots" :key="lot.id">
              <td><code>{{ lot.code }}</code></td>
              <td><strong>{{ lot.name }}</strong></td>
              <td data-field="Категория">{{ lot.category }}</td>
              <td data-field="Остаток" class="qty">{{ quantity(lot.quantity) }} {{ lot.unit }}</td>
              <td data-field="Резерв" class="qty">{{ quantity(lot.reserved) }} {{ lot.unit }}</td>
              <td data-field="Свободно" class="qty" :class="{ shortage: lot.low_stock }">
                <strong>{{ quantity(lot.free) }} {{ lot.unit }}</strong>
                <small v-if="lot.low_stock">Мин. {{ quantity(lot.minimum) }} {{ lot.unit }}</small>
              </td>
              <td data-field="Хранение">{{ lot.storage_place || '—' }}</td>
              <td data-field="Годен до" :class="{ late: lot.expired }">
                {{ lot.expiry?.includes('-') ? formatTime(lot.expiry) : lot.expiry }}
                <small v-if="lot.expired">Просрочено</small>
              </td>
              <td data-field="Допуск">
                <span :class="['badge', lot.expired ? 'expired' : lot.released ? 'released' : 'review']">
                  {{ lot.expired ? 'Истёк срок' : lot.released ? 'Допущен' : 'На проверке' }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <button v-if="result?.pages > 1" type="button" class="secondary back" @click="toHeading">
        К началу списка ↑
      </button>
    </div>
  </section>
</template>

<script setup>
import { computed, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchApi } from '../../services/api'
import { formatTime } from '../natcenter/stages'
import { quantity } from '../worklog/consumables'

const filters = [
  { id: 'all', key: 'total', label: 'Все партии' },
  { id: 'low', key: 'low', label: 'Ниже минимума' },
  { id: 'expired', key: 'expired', label: 'Просрочено' },
  { id: 'pending', key: 'pending', label: 'На проверке' }
]
const route = useRoute()
const router = useRouter()
const state = computed(() => filters.find(item => item.id === route.query.state)?.id || 'all')
const query = ref('')
const result = shallowRef(null)
const summary = shallowRef(null)
const heading = ref(null)
const busy = ref(false)
const error = ref('')
const status = computed(() => {
  if (busy.value) return 'Обновляем остатки…'
  if (!result.value) return ''
  return 'Найдено ' + result.value.total + (result.value.pages > 1 ? ' · Страница ' + result.value.page : '')
})

function show(filter, q, page = 1) {
  router.push({ name: 'warehouse', query: {
    state: filter === 'all' ? undefined : filter, q: q || undefined, page: page === 1 ? undefined : page
  } }).then(failure => { if (failure) load() })
}
function page(n) {
  show(state.value, String(route.query.q || ''), n)
}
function toHeading() {
  heading.value.focus({ preventScroll: true })
  heading.value.scrollIntoView({ block: 'start' })
}

let version = 0
async function load() {
  if (route.name !== 'warehouse') return
  const request = ++version
  busy.value = true
  error.value = ''
  query.value = String(route.query.q || '').slice(0, 240)
  const params = new URLSearchParams({
    view: 'stock', state: state.value, q: query.value, page: String(route.query.page || 1)
  })
  try {
    const data = await fetchApi('/api/warehouse/?' + params, { silent: true })
    if (request !== version) return
    summary.value = data.summary
    result.value = data
  } catch (e) {
    if (request !== version) return
    result.value = null
    error.value = e.message
  } finally {
    if (request === version) busy.value = false
  }
}
watch(() => route.fullPath, load, { immediate: true })
</script>

<style scoped>
.warehouse { container-type: inline-size; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.warehouse h1 { margin-bottom: 16px; }
.filters { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 18px; }
button { font: inherit; font-size: 14px; cursor: pointer; min-height: 42px; }
.filters button {
  display: grid; grid-template-columns: 1fr auto; align-items: center; gap: 6px; background: white;
  border: 1px solid #dfe7ef; border-radius: 12px; text-align: left; padding: 14px; color: #43566e;
}
.filters span { grid-column: 1 / -1; font-size: 13px; font-weight: 500; }
.filters strong { font-size: clamp(20px, 2vw, 26px); color: #103449; letter-spacing: -.5px; }
.filters button::after { content: ''; width: 9px; height: 9px; border-radius: 50%; background: #118579; }
.filters .low::after { background: #c97b11; }
.filters .expired::after { background: #c34759; }
.filters .pending::after { background: #587da1; }
.filters button:hover { border-color: #499d92; }
.filters button[aria-pressed="true"] { background: linear-gradient(120deg, #123f50, #087267); border-color: #136860; color: #d3faf5; }
.filters button[aria-pressed="true"] strong { color: #fff; }
.filters button[aria-pressed="true"]::after { box-shadow: 0 0 0 2px #fff; }
header, form, nav, .error { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
form { align-items: end; margin-bottom: 20px; }
label { display: grid; gap: 6px; color: #32485b; font-size: 13px; font-weight: 600; flex: 1 1 200px; min-width: 0; }
input, .secondary { border-radius: 9px; padding: 9px 14px; min-height: 42px; background: white; border: 1px solid #c8d8e2; color: #1e4351; }
input { font: inherit; font-size: 14px; font-weight: 400; width: 100%; min-width: 0; box-sizing: border-box; }
button.primary, .secondary { font-weight: 600; }
.secondary:hover:enabled { background: #f0f7f8; border-color: #9ebfca; }
button:disabled { opacity: .6; cursor: default; }
header { margin-bottom: 14px; justify-content: space-between; scroll-margin-top: 16px; }
h2 { margin: 0; font-size: 19px; }
h2 small, nav span, .empty { color: #53647b; font-size: 13px; font-weight: 400; letter-spacing: 0; }
h2 small { margin-left: 6px; }
.back { margin-top: 12px; }
th, td { font-size: 13px; padding: 12px 8px; line-height: 1.45; }
code { color: #07695e; font-weight: 650; }
tbody tr:hover { background: #f6faf9; }
tbody tr:last-child td { border-bottom: none; }
.qty { text-align: right; }
td small { display: block; font-size: 12px; }
.shortage { color: #885006; }
.late { color: #a42b47; }
.badge { padding: 4px 8px; border-radius: 8px; }
.released { color: #07695e; background: #dcf5ed; }
.review { color: #2f567d; background: #e6effc; }
.expired.badge { color: #9f2341; background: #ffeaef; }
[aria-busy="true"] { opacity: .58; }
@container (max-width: 970px) {
  table, tbody, tr, td { display: block; }
  thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  tbody { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 290px), 1fr)); gap: 14px; }
  tr { border: 1px solid #dfe7ef; border-radius: 12px; padding: 12px; }
  td { padding: 4px 0; border-bottom: none; }
  td:nth-child(2) { font-size: 16px; }
  td[data-field] { text-align: right; position: relative; padding-left: 38%; }
  td[data-field]::before { content: attr(data-field); position: absolute; left: 0; width: 35%; text-align: left; color: #53647b; }
}
@container (max-width: 655px) {
  .filters { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .filters button { padding: 10px; }
  form label { flex-basis: 100%; }
  form button { flex: 1; }
  input { font-size: 16px; }
}
@media screen and (prefers-reduced-motion: no-preference) {
  .filters button:hover { transform: translateY(-2px); }
  .filters button:active { transform: translateY(0); }
  [aria-busy] { transition: opacity .16s; }
  tbody { animation: rows-in .18s ease-out; }
  @keyframes rows-in { from { opacity: .4; transform: translateY(4px); } }
}
</style>
