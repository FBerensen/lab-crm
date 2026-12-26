<template>
  <section class="sample-hub">
    <PassportView v-if="selected" :key="selected" :target="selected" :back="back" />
    <template v-else>
      <header class="p-row">
        <h1>Образцы и планшеты</h1>
        <button v-if="data?.can_create" class="primary" @click="creating = true">+ Новый паспорт</button>
      </header>
      <nav class="p-tabs" aria-label="Разделы реестра">
        <router-link v-for="item in sections" :key="item.id" :to="{query: {section: item.id}}"
                     :class="{ selected: section === item.id }">
          <UiIcon :name="item.icon" />{{ item.label }}
        </router-link>
      </nav>
      <section class="card">
        <form class="p-filter" @submit.prevent="search">
          <label>Поиск
            <input v-model.trim="query" type="search" maxlength="120"
                   :placeholder="section === 'blocks' ? 'Планшет или место' : section === 'inbox' ? 'Код, сорт, культура' : 'Код, сорт, культура, проект'" />
          </label>
          <label v-if="section !== 'blocks'">№ ВИР
            <input v-model.trim="vir" type="search" maxlength="100" placeholder="Точный номер" />
          </label>
          <label v-if="section === 'samples'">Показать
            <select v-model="scope">
              <option value="">Все паспорта</option>
              <option value="linked">Из Наццентра</option>
              <option value="issued">На руках</option>
              <option value="confirmed">С заключением</option>
            </select>
          </label>
          <button class="primary" :disabled="loading">Найти</button>
          <button type="button" class="p-btn" @click="reset">Сбросить</button>
        </form>
        <p v-if="section === 'inbox'" class="p-note">Здесь собраны карточки Наццентра без общей пробы. После сверки руководитель может связать карточку с паспортом или создать новый.</p>
        <p v-if="error" class="error" role="alert">{{ error }} <button class="p-btn" @click="load">Повторить</button></p>
        <p v-else-if="loading" role="status">Загружаем реестр…</p>
        <template v-else-if="data">
          <div class="p-row p-summary">
            <h3>{{ sections.find(s => s.id === section).title }} <span class="p-count">{{ data.total }}</span></h3>
            <PassportPager :data="data" @page="paginate" />
          </div>
          <p v-if="!data.total" class="p-note">
            {{ query || vir || scope ? 'По заданным условиям ничего не найдено.' : 'В этом разделе пока нет записей.' }}
          </p>
          <table v-else class="p-table">
            <thead>
              <tr><th v-for="label in headings[section]" :key="label">{{ label }}</th></tr>
            </thead>
            <tbody>
              <tr v-for="row in data.rows" :key="row.id">
                <template v-if="section === 'samples'">
                  <td><router-link class="p-code" :to="open('sample', row.id)">{{ row.code }} ↗</router-link><small>{{ row.kind }}</small></td>
                  <td data-field="Каталог">{{ row.batch?.crop || row.species || '—' }}<small>{{ [row.vir && 'ВИР ' + row.vir, row.batch?.variety].filter(Boolean).join(' · ') || 'Нет номера ВИР' }}</small></td>
                  <td data-field="Проекты">{{ row.projects.join(' · ') }}</td>
                  <td data-field="Хранение">{{ row.issued ? 'На руках' : row.location || 'Не указано' }}</td>
                  <td data-field="Заключение"><span class="p-badge" :class="{ good: row.confirmed }">{{ row.confirmed ? 'Утверждено' : 'Нет итогового' }}</span></td>
                </template>
                <template v-else-if="section === 'inbox'">
                  <td><router-link class="p-code" :to="open('batch', row.id)">{{ row.code }} ↗</router-link></td>
                  <td data-field="Культура">{{ row.crop }}<small>{{ row.variety }}</small></td>
                  <td data-field="№ ВИР">{{ row.catalog_number || 'Нужна сверка' }}</td>
                  <td data-field="Внёс">{{ row.registered_by || '—' }}</td><td data-field="Дата">{{ formatTime(row.date) }}</td>
                </template>
                <template v-else>
                  <td><strong>{{ row.name }}</strong><small>{{ row.code }}</small></td>
                  <td data-field="Дата">{{ formatTime(row.date) }}</td><td data-field="Внёс">{{ row.author }}</td>
                  <td data-field="Место">{{ row.location || '—' }}</td><td data-field="ДНК / Вода, мкл">{{ row.dna }} / {{ row.water }}</td>
                  <td data-field="Лунки">{{ row.filled }} / 96</td>
                </template>
              </tr>
            </tbody>
          </table>
          <PassportPager v-if="data.rows.length > 10" :data="data" @page="paginate" />
        </template>
      </section>
      <EnrollDialog v-if="creating" @close="creating = false" @saved="created" />
    </template>
  </section>
</template>

<script setup>
import { computed, defineAsyncComponent, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchApi } from '../../services/api'
import UiIcon from '../../components/UiIcon.vue'
import { formatTime } from '../natcenter/stages'
import PassportPager from './PassportPager.vue'
const EnrollDialog = defineAsyncComponent(() => import('./EnrollDialog.vue'))
const PassportView = defineAsyncComponent(() => import('./PassportView.vue'))

const sections = [
  { id: 'samples', icon: 'documents', label: 'Паспорта', title: 'Реестр образцов' },
  { id: 'inbox', icon: 'natcenter', label: 'Наццентр без паспорта', title: 'Без привязки' },
  { id: 'blocks', icon: 'warehouse', label: 'Планшеты', title: 'Исходные блоки' }
]
const headings = {
  samples: ['Проба', 'Культура и № ВИР', 'Проекты', 'Хранение', 'Заключение'],
  inbox: ['Код регистрации', 'Культура и сорт', '№ ВИР', 'Зарегистрировал', 'Дата'],
  blocks: ['Планшет', 'Дата', 'Исполнитель', 'Хранение', 'ДНК / Вода, мкл', 'Заполнено']
}
const route = useRoute()
const router = useRouter()
const loading = ref(false)
const data = shallowRef(null)
const error = ref('')
const query = ref('')
const vir = ref('')
const scope = ref('')
const creating = ref(false)
const section = computed(() => sections.find(item => item.id === route.query.section)?.id || 'samples')
const selected = computed(() => {
  for (const key of ['sample', 'batch']) {
    const id = route.query[key]
    if (typeof id === 'string' && /^[1-9]\d{0,17}$/.test(id)) return key + '/' + id
  }
  return ''
})
const back = computed(() => {
  if (route.query.from === 'natcenter') return { path: '/natcenter' }
  const filters = { ...route.query }
  delete filters.sample
  delete filters.batch
  return { path: '/samples', query: filters }
})
const open = (key, id) => ({ query: { ...route.query, [key]: id } })
function created(sample) {
  creating.value = false
  router.push(open('sample', sample.id))
}
function search() {
  const params = { section: section.value, q: query.value, vir: vir.value, scope: scope.value }
  router.push({ query: params }).then(failure => { if (failure) load() })
}
function reset() {
  query.value = vir.value = scope.value = ''
  search()
}
const paginate = page => router.push({ query: { ...route.query, page } })
let revision = 0
async function load() {
  const token = ++revision
  if (selected.value || route.name !== 'samples') return
  const p = route.query
  query.value = typeof p.q === 'string' ? p.q : ''
  vir.value = typeof p.vir === 'string' ? p.vir : ''
  scope.value = typeof p.scope === 'string' ? p.scope : ''
  const params = new URLSearchParams({
    section: section.value, q: query.value, vir: vir.value, scope: scope.value, page: p.page || 1
  })
  loading.value = true
  error.value = ''
  try {
    const result = await fetchApi('/api/passports/?' + params, { silent: true })
    if (token === revision) data.value = result
  } catch (e) {
    if (token === revision) error.value = e.message
  } finally {
    if (token === revision) loading.value = false
  }
}
watch(() => route.fullPath, load, { immediate: true })
</script>
<style src="./passport.css"></style>
