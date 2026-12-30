<template>
  <section>
    <h1>Гель-электрофорез</h1>
    <ContextualTips module="electrophoresis" />

    <form class="card filters" @submit.prevent="find">
      <label>№ записи
        <input v-model.trim="gelId" inputmode="numeric" pattern="[0-9]+" placeholder="Все записи" maxlength="19" />
      </label>
      <label>Исходный блок на фото
        <input v-model.trim="block" placeholder="Например, ИБ-000001" maxlength="22" />
      </label>
      <button class="primary" :disabled="loading">Найти</button>
      <button v-if="gelId || block || route.query.block || route.query.gel" class="secondary" type="button" @click="reset">Сбросить</button>
      <span v-if="data">Записей · {{ data.total }}</span>
    </form>

    <p v-if="loading" role="status">Загружаем журнал…</p>
    <div v-else-if="error" class="card error" role="alert">
      {{ error }} <button class="secondary" @click="load">Повторить</button>
    </div>
    <template v-else-if="data">
      <article v-for="gel in data.gels" :key="gel.id" class="card">
        <header>
          <h3>Гель №{{ gel.id }} · {{ gel.actual_day.split('-').reverse().join('.') }}</h3>
          <span>{{ gel.status }} · {{ gel.actor }}</span>
        </header>
        <p><strong>{{ gel.task }}</strong> · Выполнение методики {{ gel.laboratory_run }}</p>
        <p>Агароза {{ gel.agarose_percent }}% · {{ gel.voltage_v }} В · {{ gel.duration_min }} мин · Партия буфера {{ gel.buffer_lot }} · Маркер {{ gel.marker_name }}</p>
        <div v-if="gel.lanes.length" class="lanes">
          <table>
            <thead>
              <tr>
                <th>Дорожка №</th>
                <th>Проба / контроль</th>
                <th>Объём, мкл</th>
                <th>Размер фрагмента, п.н.</th>
                <th>Оценка дорожки</th>
                <th>Примечание</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="lane in gel.lanes" :key="lane.lane_number">
                <td><strong>#{{ lane.lane_number }}</strong></td>
                <td>{{ lane.sample }}</td>
                <td>{{ lane.sample_volume_ul }}</td>
                <td>{{ lane.band_size_bp }}</td>
                <td>{{ lane.quality }}</td>
                <td>{{ lane.note || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="gel.result_summary">{{ gel.result_summary }}</p>
        <GelPhotos :gel="gel" :limits="data.limits" @added="gel.photos.unshift($event)" />
      </article>
      <div v-if="!data.gels.length" class="card">
        <h3>Записей не найдено</h3>
        <p v-if="route.query.block">В журнале нет доступных снимков, привязанных к этому блоку.</p>
        <p v-else-if="!route.query.gel">Добавить запись геля и дорожки можно в разделе гель-электрофореза в админке.</p>
      </div>
      <nav v-if="data.pages > 1" aria-label="Страницы журнала">
        <button class="secondary" :disabled="data.page === 1" @click="toPage(data.page - 1)">Назад</button>
        <span>{{ data.page }} из {{ data.pages }}</span>
        <button class="secondary" :disabled="data.page === data.pages" @click="toPage(data.page + 1)">Далее</button>
      </nav>
    </template>
  </section>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchApi } from '../../services/api'
import ContextualTips from '../../components/ContextualTips.vue'
import GelPhotos from './GelPhotos.vue'

const route = useRoute()
const router = useRouter()
const gelId = ref('')
const block = ref('')
const data = ref(null)
const error = ref('')
const loading = ref(false)
let generation = 0

function find() {
  const query = {}
  if (gelId.value) query.gel = gelId.value
  if (block.value) query.block = block.value
  if (router.resolve({ query }).fullPath === route.fullPath) load()
  else router.push({ query })
}

function reset() {
  gelId.value = ''
  block.value = ''
  find()
}

function toPage(page) {
  router.push({ query: { ...route.query, page } })
}

async function load() {
  const seq = ++generation
  gelId.value = String(route.query.gel || '')
  block.value = String(route.query.block || '')
  const params = new URLSearchParams({ gel: gelId.value, block: block.value, page: route.query.page || 1 })
  loading.value = true
  error.value = ''
  data.value = null
  try {
    const response = await fetchApi('/api/electrophoresis/?' + params, { silent: true })
    if (seq === generation) data.value = response
  } catch (e) {
    if (seq === generation) error.value = e.message
  } finally {
    if (seq === generation) loading.value = false
  }
}

watch(() => route.query, load, { immediate: true })
</script>

<style scoped>
.filters, header, nav { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.filters { align-items: end; }
.filters span { align-self: center; margin-left: auto; }
label { display: grid; gap: 6px; font-size: 14px; font-weight: 600; min-width: 0; }
input, .secondary { border: 1px solid #bdd1dd; border-radius: 9px; background: white; color: inherit; padding: 11px 12px; font: inherit; min-width: 0; min-height: 43px; box-sizing: border-box; }
.secondary { cursor: pointer; color: #075e57; font-weight: 600; }
.secondary:disabled { opacity: .5; cursor: default; }
header { justify-content: space-between; }
header h3 { margin: 0; }
.lanes { overflow-x: auto; }
p, span { color: #475569; font-size: 14px; line-height: 1.5; margin: 9px 0; overflow-wrap: anywhere; }
nav { justify-content: center; }
@media (max-width: 600px) {
  label { width: 100%; }
  header { gap: 0; }
}
</style>
