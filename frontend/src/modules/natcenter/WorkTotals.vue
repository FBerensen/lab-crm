<template>
  <section>
    <header>
      <h2>Объём работ</h2>
      <button class="primary" :disabled="loading" @click="adding = true">+ Записать объём</button>
    </header>
    <p>Укажите общее количество, если нет списка кодов. Такие записи не меняют статусы образцов.
      {{ supervisor ? 'Можно посмотреть итоги всего отдела.' : 'Здесь видны ваши записи и работы с вашим участием.' }}</p>
    <div class="bar">
      <ReportPeriod :loading="loading" @change="apply" />
      <button v-if="supervisor" :disabled="loading" @click="mine = !mine; load(1)">
        {{ mine ? 'Весь отдел' : 'Только мои' }}
      </button>
    </div>
    <p v-if="message" role="status">{{ message }}</p>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <p v-if="loading" role="status">Загружаем записи…</p>
    <template v-if="data">
      <div class="cards">
        <div v-for="stage in stages" :key="stage.id">
          <span>{{ stage.title }}</span><strong>{{ data.totals[stage.id] }}</strong>
        </div>
      </div>
      <section class="card">
        <h3>{{ supervisor && !mine ? 'Записи отдела' : 'Мои записи и участие' }}</h3>
        <p v-if="!data.rows.length">За выбранный период записей нет.</p>
        <article v-for="row in data.rows" :key="row.id" :class="{ removed: row.removed }">
          <div>
            <small>{{ formatTime(row.worked_on) }}</small>
            <strong>{{ titles[row.stage] }} · {{ row.quantity }} шт.</strong>
          </div>
          <div>
            <strong>{{ row.participants.join(', ') }}</strong>
            <small>Автор записи — {{ row.actor }} · {{ formatTime(row.at) }}</small>
            <p v-if="row.comment">{{ row.comment }}</p>
          </div>
          <small v-if="row.removed">Снято</small>
          <div v-else-if="row.can_remove && confirming === row.id" class="confirm">
            <button type="button" :disabled="loading" @click="remove(row)">Подтвердить снятие</button>
            <button type="button" @click="confirming = null">Отмена</button>
          </div>
          <button v-else-if="row.can_remove" :disabled="loading" @click="confirming = row.id">Снять запись</button>
        </article>
        <div v-if="data.pages > 1" class="pager">
          <button :disabled="loading || data.page === 1" @click="load(data.page - 1)">Назад</button>
          {{ data.page }} из {{ data.pages }}
          <button :disabled="loading || data.page === data.pages" @click="load(data.page + 1)">Далее</button>
        </div>
      </section>
    </template>
    <GroupWorkDialog v-if="adding" @close="adding = false" @created="created" />
  </section>
</template>
<script setup>
import { onMounted, ref } from 'vue'
import { fetchApi, postApi } from '../../services/api'
import { stages, formatTime } from './stages'
import ReportPeriod from './ReportPeriod.vue'
import GroupWorkDialog from './GroupWorkDialog.vue'

defineProps({ supervisor: Boolean })
const data = ref(null)
const loading = ref(false)
const adding = ref(false)
const confirming = ref(null)
const mine = ref(false)
const message = ref('')
const error = ref('')
const titles = Object.fromEntries(stages.map(stage => [stage.id, stage.title]))
let period = {}

async function load(page = 1, feedback = '') {
  loading.value = true
  message.value = feedback
  error.value = ''
  confirming.value = null
  const params = new URLSearchParams({ ...period, page, mine: mine.value ? 1 : 0 })
  try {
    data.value = await fetchApi('/api/natcenter/summary-work/?' + params)
  } catch {
    // Ошибка загрузки отображается в общей панели приложения.
  } finally {
    loading.value = false
  }
}

function apply(range) {
  period = range
  load()
}

function created(result) {
  adding.value = false
  load(1, 'Запись сохранена. Количество — ' + result.quantity + '.')
}

async function remove(row) {
  loading.value = true
  try {
    await postApi('/api/natcenter/summary-work/', { remove: row.id })
    await load(data.value.page, 'Запись снята. Итоги обновлены.')
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>
<style scoped>
@import './reports.css';
article { display: grid; align-items: center; grid-template-columns: 1fr 1.5fr auto; gap: 12px; padding: 16px 0; border-top: 1px solid #dce5eb; overflow-wrap: anywhere; }
article strong, article small { display: block; line-height: 1.6; }
article p { margin: 4px 0; white-space: pre-wrap; }
article.removed { color: #526576; background: #f7fafb; }
.removed strong { font-weight: 400; text-decoration: line-through; }
.confirm { display: grid; gap: 8px; }
@media (max-width: 760px) {
  article { grid-template-columns: 1fr; gap: 6px; }
}
</style>
