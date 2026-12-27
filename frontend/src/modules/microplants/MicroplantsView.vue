<template>
  <section class="mp" aria-label="Микроклональное размножение">
    <router-link v-if="detail" class="mp-link mp-back" :to="back">← {{ token ? 'К образцам' : 'К партиям среды' }}</router-link>
    <template v-else>
      <header class="mp-row mp-heading">
        <div>
          <div class="mp-kicker">Тестовый раздел</div>
          <h1>Микроклональное размножение</h1>
        </div>
        <button class="primary" :disabled="!data || opening" @click="edit(batches ? 'batch' : 'card')">
          {{ batches ? '+ Новая партия' : '+ Новый образец' }}
        </button>
      </header>
      <div v-if="data?.summary" class="mp-metrics">
        <div v-for="[label, value] in metrics" :key="label"><span>{{ label }}</span><strong>{{ value }}</strong></div>
      </div>
      <nav class="mp-tabs" aria-label="Реестры">
        <router-link :class="{ active: !batches }" :to="{ name: 'microplants' }"><UiIcon name="documents" /> Образцы</router-link>
        <router-link :class="{ active: batches }" :to="{ name: 'microplants', query: { tab: 'batches' } }"><UiIcon name="solutions" /> Партии среды</router-link>
      </nav>
    </template>

    <p v-if="error" class="card error" role="alert">{{ error }} <button class="mp-btn" @click="load()">Обновить</button></p>
    <p v-if="busy && !data" role="status">Загружаем данные…</p>
    <p v-if="opening" role="status">Открываем форму…</p>
    <template v-if="data">
      <PlantPassport v-if="detail" :key="token ? token + data.revision : batch" :data="data" @dialog="edit" />
      <section v-else class="card" :aria-busy="busy">
        <form class="mp-query" @submit.prevent="search">
          <label>Поиск
            <input v-model.trim="query" type="search" maxlength="80"
                   :placeholder="batches ? 'Код или название партии' : 'Код, культура, сорт, партия или номер в каталоге'" />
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
        <p v-if="!data.total" class="mp-quiet">{{ route.query.q || route.query.status ? 'По заданным условиям ничего не найдено.' : 'Здесь пока нет записей.' }}</p>
        <table v-else class="mp-table">
          <thead>
            <tr v-if="batches"><th>Код партии</th><th>Название</th><th>Кто приготовил</th><th>Образцов</th><th>Затраты</th></tr>
            <tr v-else><th>Образец</th><th>Культура и сорт</th><th>Состояние</th><th>Партия среды</th><th>Ответственный</th><th>Затраты</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in data.rows" :key="row.token || row.id">
              <template v-if="batches">
                <td><router-link class="mp-link" :to="open(row)">{{ row.code }} ↗</router-link><small>{{ formatTime(row.date) }}</small></td>
                <td data-field="Название">{{ row.title }}</td>
                <td data-field="Кто приготовил">{{ row.prepared_by.name }}</td>
                <td data-field="Образцов">{{ row.card_count }}</td>
                <td data-field="Затраты">{{ money(row.cost_total) }}</td>
              </template>
              <template v-else>
                <td><router-link class="mp-link" :to="open(row)">{{ row.code }} ↗</router-link><small>{{ row.catalogue ? 'Кат. № ' + row.catalogue : formatTime(row.date) }}</small></td>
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
  </section>
</template>

<script setup>
import { computed, defineAsyncComponent, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchApi } from '../../services/api'
import UiIcon from '../../components/UiIcon.vue'
import { formatTime } from '../natcenter/stages'
import { api, batchUrl, cardUrl, money, silent } from './plants'
import PlantPassport from './PlantPassport.vue'
const EntryDialog = defineAsyncComponent(() => import('./EntryDialog.vue'))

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
  return [['Паспортов', s.cards], ['Растений, шт.', s.quantity], ['Партий среды', s.batches], ['Общие затраты', money(s.cost)]]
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
