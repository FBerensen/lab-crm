<template>
  <section class="mp" aria-label="Микроклональное размножение">
    <router-link v-if="detail" class="mp-link mp-back" :to="back">← {{ token ? 'К образцам' : 'К партиям среды' }}</router-link>
    <template v-else>
      <header class="mp-banner">
        <div class="mp-intro">
          <svg class="mp-sketch" viewBox="0 0 310 148" preserveAspectRatio="xMaxYMax meet" fill="none" aria-hidden="true">
            <g stroke="#c1ffea" opacity=".24">
              <circle cx="184" cy="93" r="66" /><circle cx="184" cy="93" r="91" stroke-dasharray="3 5" />
              <path d="M75 93h27m-13-14v28m168-78h21m-10-10v20M42 129h288" />
              <path d="M15 80c52 4 120-58 187-44s76 76 129 20M-6 68c68 8 108-64 203-47s76 67 132 18" />
            </g>
            <g stroke="#bafddc" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
              <path d="M183 167c7-46 0-84 19-112M186 134q-13-33-46-53m49 30q17-29 54-39" />
              <path d="M195 74c-18-22-9-49 42-66-5 23 0 56-42 66Z" fill="#309f81" />
              <path d="M164 103c-44 3-56-20-62-53 34 3 65 19 62 53Z" fill="#1e866f" />
              <path d="M210 90c19-37 52-28 79-19-24 20-40 41-79 19Z" fill="#57ba88" />
              <path d="M195 74q8-30 30-51m-61 80q-16-25-47-42m93 29q26-15 58-15" />
              <path d="M199 61l16-7m-9-9 1-13m-53 56-20-6m100-1 14 8" stroke-width="1.5" />
            </g>
            <g fill="#c6ffce"><circle cx="98" cy="129" r="3" /><circle cx="77" cy="43" r="3" /><circle cx="268" cy="29" r="3" /></g>
          </svg>
          <div class="mp-kicker">Коллекции <span>Тестовый раздел</span></div>
          <h1>Микроклональное размножение</h1>
          <p v-if="session?.demo_wifi"><UiIcon name="wifi" /> В этой сети Wi-Fi паспорт доступен на телефоне по QR-коду. Только просмотр.</p>
          <p v-else-if="session?.demo"><UiIcon name="phone" /> Для просмотра с телефона запустите Demo-WiFi.bat на компьютере.</p>
        </div>
        <div v-if="data?.summary" class="mp-metrics">
          <div v-for="[icon, label, value] in metrics" :key="icon">
            <UiIcon :name="icon" /><span>{{ label }}</span><strong>{{ value }}</strong>
          </div>
        </div>
      </header>
      <div class="mp-row mp-actions">
        <nav class="mp-tabs" aria-label="Реестры">
          <router-link :class="{ active: !batches }" :to="{ name: 'microplants' }" :aria-current="!batches ? 'page' : null"><UiIcon name="documents" /> Образцы</router-link>
          <router-link :class="{ active: batches }" :to="{ name: 'microplants', query: { tab: 'batches' } }" :aria-current="batches ? 'page' : null"><UiIcon name="solutions" /> Партии среды</router-link>
        </nav>
        <button class="primary" :disabled="!data || opening" @click="edit(batches ? 'batch' : 'card')">
          {{ batches ? '+ Новая партия' : '+ Новый образец' }}
        </button>
      </div>
    </template>

    <p v-if="error" class="card error" role="alert">{{ error }} <button class="mp-btn" @click="load()">Обновить</button></p>
    <p v-if="busy && !data" role="status">Загружаем данные…</p>
    <p v-if="opening" role="status">Открываем форму…</p>
    <template v-if="data">
      <PlantPassport v-if="detail" :key="token ? token + data.revision : batch" :data="data" @dialog="edit" />
      <section v-else class="card mp-register" :aria-busy="busy">
        <form class="mp-query" :class="{ 'mp-batch-query': batches }" @submit.prevent="search">
          <label class="mp-search">Поиск
            <UiIcon name="find" />
            <input v-model.trim="query" type="search" maxlength="80"
                   :placeholder="batches ? 'Код или название партии' : 'Код, этикетка, культура, сорт или номер в каталоге'" />
          </label>
          <label v-if="!batches">Состояние
            <select v-model="status">
              <option value="">Все состояния</option>
              <option v-for="s in data.statuses" :key="s.id" :value="s.id">{{ s.name }}</option>
            </select>
          </label>
          <button type="submit" class="primary" :disabled="busy">Найти</button>
          <button type="button" class="mp-btn" @click="reset">Сбросить</button>
        </form>
        <div class="mp-row mp-list-top">
          <h2>{{ batches ? 'Партии среды' : 'Образцы' }} <small>{{ data.total }}</small></h2>
          <span v-if="busy" role="status">Обновляем…</span>
          <div v-if="data.pages > 1" class="mp-row">
            <button type="button" class="mp-btn" :disabled="busy || data.page === 1" @click="page(data.page - 1)">Назад</button>
            <small>{{ data.page }} из {{ data.pages }}</small>
            <button type="button" class="mp-btn" :disabled="busy || data.page === data.pages" @click="page(data.page + 1)">Далее</button>
          </div>
        </div>
        <div v-if="!batches && (data.total || selected.size)" class="mp-selection" :class="{ 'has-selection': selected.size }">
          <label class="mp-page-check">
            <input type="checkbox" aria-label="Выбрать все на странице" :disabled="!data.rows.length || pageTooLarge"
                   :checked="allChecked" :indeterminate="pageCount > 0 && !allChecked" @change="togglePage($event.target.checked)" />
            Все на странице
          </label>
          <div class="mp-tally" role="status" aria-atomic="true">
            <strong>Выбрано {{ selected.size }} из {{ limit }}</strong>
            <small v-if="selected.size > pageCount">Вне страницы · {{ selected.size - pageCount }}</small>
          </div>
          <div class="mp-row mp-print-actions">
            <button type="button" class="mp-link" :disabled="!selected.size" @click="selected.clear()">Снять выбор</button>
            <button type="button" class="primary" :disabled="!selected.size" @click="printCards = [...selected.values()]">
              <svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true">
                <path d="M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6zM17 11h2"/>
              </svg>
              Печать этикеток
            </button>
          </div>
          <small v-if="selected.size >= limit" class="mp-limit">Выбрано максимум {{ limit }} образцов. Чтобы добавить другой, снимите одну из отметок.</small>
          <small v-else-if="pageTooLarge" class="mp-limit">Вся страница превысит лимит. Отметьте нужные образцы по одному.</small>
        </div>
        <p v-if="!data.total" class="mp-quiet">{{ route.query.q || route.query.status ? 'По заданным условиям ничего не найдено.' : 'Здесь пока нет записей.' }}</p>
        <table v-else class="mp-table" :class="{ 'mp-cards': !batches }">
          <thead>
            <tr v-if="batches"><th>Код партии</th><th>Название</th><th>Кто приготовил</th><th>Образцов</th><th>Затраты</th></tr>
            <tr v-else><th>Образец</th><th>Культура и сорт</th><th>Состояние</th><th>Партия среды</th><th>Ответственный</th><th>Затраты</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in data.rows" :key="row.token || row.id" :class="{ 'mp-selected': selected.has(row.token) }">
              <template v-if="batches">
                <td><router-link class="mp-link" :to="open(row)">{{ row.code }} ↗</router-link><small>{{ formatTime(row.date) }}</small></td>
                <td data-field="Название">{{ row.title }}</td>
                <td data-field="Кто приготовил">{{ row.prepared_by.name }}</td>
                <td data-field="Образцов">{{ row.card_count }}</td>
                <td data-field="Затраты">{{ money(row.cost_total) }}</td>
              </template>
              <template v-else>
                <td>
                  <div class="mp-select-code">
                    <label>
                      <input type="checkbox" :aria-label="'Выбрать ' + row.code" :checked="selected.has(row.token)"
                             :disabled="selected.size >= limit && !selected.has(row.token)" @change="toggle(row, $event.target.checked)" />
                    </label>
                    <div>
                      <router-link class="mp-link" :to="open(row)">{{ row.code }} ↗</router-link>
                      <small>{{ row.catalogue ? 'Кат. № ' + row.catalogue : formatTime(row.date) }}</small>
                    </div>
                  </div>
                </td>
                <td data-field="Образец">{{ row.crop }}<small>{{ row.variety }}</small></td>
                <td data-field="Состояние"><span class="mp-state" :class="row.status">{{ row.status_name }}</span><small>{{ row.quantity }} шт.</small></td>
                <td data-field="Партия среды">
                  <template v-if="row.batch">
                    <router-link class="mp-link" :to="batchUrl(row.batch.id)">{{ row.batch.code }}</router-link>
                    <small>{{ row.batch.prepared_by.name }}</small>
                  </template>
                  <span v-else>—</span>
                </td>
                <td data-field="Ответственный">{{ row.owner.name }}<small>{{ row.location }}</small></td>
                <td data-field="Затраты">{{ money(row.cost_total) }}</td>
              </template>
            </tr>
          </tbody>
        </table>
      </section>
      <EntryDialog v-if="dialog" :type="dialog" :target="detail ? data : null" :options="options"
                   @close="dialog = ''" @saved="saved" />
    </template>
    <LabelDialog v-if="printCards" :cards="printCards" :local="local"
                 @issued="selected.clear()" @close="printCards = null" />
  </section>
</template>

<script setup>
import { computed, defineAsyncComponent, ref, shallowReactive, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchApi, session } from '../../services/api'
import UiIcon from '../../components/UiIcon.vue'
import { formatTime } from '../natcenter/stages'
import { api, batchUrl, cardUrl, money, silent } from './plants'
import PlantPassport from './PlantPassport.vue'
const EntryDialog = defineAsyncComponent(() => import('./EntryDialog.vue'))
const LabelDialog = defineAsyncComponent(() => import('./LabelDialog.vue'))

const route = useRoute()
const router = useRouter()
const token = computed(() => route.params.token || '')
const batch = computed(() => !token.value && /^[1-9]\d*$/.test(route.query.batch) ? route.query.batch : '')
const detail = computed(() => Boolean(token.value || batch.value))
const batches = computed(() => route.query.tab === 'batches' || batch.value)
const back = computed(() => {
  const params = { ...route.query }
  delete params.batch
  if (batch.value) params.tab = 'batches'
  return { name: 'microplants', query: params }
})
const options = shallowRef(null)
const data = shallowRef(null)
const limit = 50
const selected = shallowReactive(new Map())
// Диалог сохраняет состав выпущенной серии до закрытия, даже после очистки отметок.
const printCards = shallowRef(null)
const origin = new URL(session.value?.microplants_origin || window.location.origin)
const local = ['localhost', '127.0.0.1', '[::1]'].includes(origin.hostname)
const pageCount = computed(() => data.value.rows.filter(row => selected.has(row.token)).length)
const allChecked = computed(() => pageCount.value > 0 && pageCount.value === data.value.rows.length)
const pageTooLarge = computed(() => selected.size + data.value.rows.length - pageCount.value > limit)
function toggle(row, checked) {
  if (!checked) selected.delete(row.token)
  else if (selected.size < limit) selected.set(row.token, row)
}
function togglePage(checked) {
  if (checked && pageTooLarge.value) return
  for (const row of data.value.rows) toggle(row, checked)
}
const error = ref('')
const busy = ref(false)
const query = ref('')
const status = ref('')
const dialog = ref('')
const opening = ref(false)
async function edit(kind) {
  if (opening.value || !data.value) return
  const request = sequence
  opening.value = true
  error.value = ''
  try {
    const records = await fetchApi(api + 'options/', silent)
    if (request !== sequence) return
    options.value = records
    dialog.value = kind
  } catch (e) {
    if (request === sequence) error.value = e.message
  } finally { opening.value = false }
}
const metrics = computed(() => {
  const s = data.value.summary
  return [
    ['documents', 'Паспортов', s.cards], ['microplants', 'Растений, шт.', s.quantity],
    ['solutions', 'Партий среды', s.batches], ['costs', 'Общие затраты', money(s.cost)]
  ]
})
function open(row) {
  const link = row.token ? cardUrl(row.token) : batchUrl(row.id)
  return { ...link, query: { ...route.query, ...link.query } }
}
function search() {
  router.push({ query: { tab: batches.value ? 'batches' : undefined, q: query.value || undefined,
    status: !batches.value && status.value ? status.value : undefined } }).then(failure => { if (failure) load() })
}
function page(n) { router.push({ query: { ...route.query, page: n } }) }
function reset() { query.value = status.value = ''; search() }
function saved(result) {
  const type = dialog.value
  dialog.value = ''
  if (type === 'batch') router.push(batchUrl(result.id))
  else if (type === 'card' || type === 'child') router.push(cardUrl(result.token))
  else if (type === 'edit') data.value = result
  else load()
}

let sequence = 0
async function load(clear = false) {
  const request = ++sequence
  error.value = dialog.value = ''
  busy.value = true
  if (clear || detail.value) data.value = null
  query.value = String(route.query.q || '').slice(0, 80)
  status.value = String(route.query.status || '')
  const params = new URLSearchParams({ q: query.value, page: String(route.query.page || 1) })
  if (!batches.value && status.value) params.set('status', status.value)
  const path = token.value ? encodeURIComponent(token.value) + '/' : batch.value ? 'batches/' + batch.value + '/'
    : (batches.value ? 'batches/' : '') + '?' + params
  try {
    const result = await fetchApi(api + path, silent)
    if (request === sequence) data.value = result
  } catch (e) {
    if (request === sequence) { data.value = null; error.value = e.message }
  } finally { if (request === sequence) busy.value = false }
}
watch(() => route.fullPath, () => load(true), { immediate: true })
</script>

<style src="./microplants.css"></style>
