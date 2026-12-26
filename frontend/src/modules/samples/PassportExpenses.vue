<template>
  <section class="expenses" :aria-busy="busy">
    <div class="top">
      <h3>План по задачам</h3>
      <button type="button" :disabled="busy" @click="load()">Обновить расходы</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="busy" role="status">Обновляем расходы…</p>
    <p v-else-if="notice" role="status">{{ notice }}</p>

    <template v-if="data">
      <p v-if="!data.approver">Здесь видны планы ваших задач и ваши записи журнала.</p>
      <p v-if="!data.plans.total">Для этого образца нет доступных планов расхода.</p>
      <ul v-else class="plans">
        <li v-for="plan in data.plans.rows" :key="plan.id">
          <div>
            <strong>{{ plan.lot }}</strong> · {{ plan.code }}
            <small>Задача №{{ plan.task_id }} · {{ plan.task }} · {{ plan.owner }}</small>
          </div>
          <div class="amount">
            <strong>{{ quantity(plan.quantity) }} {{ plan.unit }}</strong>
            <small>{{ scope(plan.samples) }}</small>
          </div>
        </li>
      </ul>
      <StatsPager :result="data.plans" :busy="busy" @change="load(data.entries.page, $event)" />

      <h3>Заявки по журналу работ</h3>
      <p v-if="!data.entries.total">Пока нет доступных заявок с этой пробой.</p>
      <p v-else>В групповых записях показан расход на все пробы вместе. Каждая заявка проводится один раз.</p>
      <article v-for="entry in data.entries.rows" :key="entry.id">
        <header>
          <strong>№{{ entry.id }} · {{ entry.operation }}</strong>
          <span class="badge" :class="entry.status">{{ entry.status === 'posted' ? 'Проведено' : 'Ждёт подтверждения' }}</span>
        </header>
        <small>
          {{ formatTime(entry.day) }} · {{ entry.actor }} · {{ scope(entry.samples) }}
          <span v-if="entry.correction_of"> · Исправление записи №{{ entry.correction_of }}</span>
        </small>
        <small v-if="entry.task_id">Задача №{{ entry.task_id }} · {{ entry.task }}</small>
        <ul>
          <li v-for="line in entry.lines" :key="line.id">
            <div class="product">
              <strong>{{ line.lot }}</strong>
              <small>{{ line.code }} · {{ line.source }}</small>
            </div>
            <div class="amount">
              <small>Заявлено</small>
              <strong>{{ quantity(line.requested) }} {{ line.unit }}</strong>
            </div>
            <div class="amount">
              <small>Списано<span v-if="line.movement_id"> · №{{ line.movement_id }}</span></small>
              <strong>{{ line.posted == null ? '—' : quantity(line.posted) + ' ' + line.unit }}</strong>
            </div>
          </li>
        </ul>
        <small v-if="entry.posted_by">Провёл {{ entry.posted_by }} · {{ formatTime(entry.posted_at) }}</small>
        <template v-else-if="entry.revision">
          <div v-if="confirming === entry.id" class="confirm">
            <p>Провести все строки заявки №{{ entry.id }}? Остатки на складе уменьшатся сразу.</p>
            <button type="button" class="primary" :disabled="busy" @click="approve(entry)">Подтвердить списание</button>
            <button type="button" :disabled="busy" @click="confirming = null">Отмена</button>
          </div>
          <button v-else type="button" :disabled="busy || !!error" @click="confirming = entry.id">Провести расход</button>
        </template>
      </article>
      <StatsPager :result="data.entries" :busy="busy" @change="load($event)" />
    </template>
  </section>
</template>

<script setup>
import { computed, ref, shallowRef, watch } from 'vue'
import { fetchApi, postApi } from '../../services/api'
import { formatTime } from '../natcenter/stages'
import StatsPager from '../natcenter/StatsPager.vue'

const props = defineProps({ sampleId: { type: Number, required: true } })
const endpoint = computed(() => '/api/passports/sample/' + props.sampleId + '/expenses/')
const data = shallowRef(null)
const busy = ref(false)
const confirming = ref(null)
const error = ref('')
const notice = ref('')
let sequence = 0

const scope = count => count === 1 ? 'Только эта проба' : 'Проб в группе · ' + count
const quantity = value => String(value).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '').replace('.', ',')

async function load(page = data.value?.entries.page || 1, plans = data.value?.plans.page || 1, message = '') {
  const request = ++sequence
  busy.value = true
  confirming.value = null
  notice.value = message
  error.value = ''
  try {
    const result = await fetchApi(endpoint.value + '?page=' + page + '&plans=' + plans, { silent: true })
    if (request === sequence) data.value = result
  } catch (e) {
    if (request === sequence) {
      data.value = null
      error.value = e.message
    }
  } finally {
    if (request === sequence) busy.value = false
  }
}

async function approve(entry) {
  if (busy.value || entry.id !== confirming.value) return
  const request = ++sequence
  busy.value = true
  notice.value = ''
  try {
    const result = await postApi(endpoint.value, { worklog: entry.id, revision: entry.revision })
    if (request === sequence) {
      await load(data.value.entries.page, data.value.plans.page,
        result.created ? 'Расход проведён.' : 'Расход уже был проведён. Повторного списания нет.')
    }
  } catch (e) {
    if (request === sequence) {
      error.value = e.message
      confirming.value = null
      busy.value = false
    }
  }
}

watch(() => props.sampleId, () => {
  data.value = null
  load()
}, { immediate: true })
</script>

<style scoped>
.expenses { container-type: inline-size; font-size: 14px; line-height: 1.45; overflow-wrap: anywhere; }
.top, header, .confirm { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.top, header { justify-content: space-between; }
h3 { font-size: 16px; margin: 20px 0 8px; }
.top h3 { margin: 0; }
small, p { display: block; color: #526576; font-size: 13px; margin: 4px 0; }
[role=status], .posted { color: #08695e; }
[role=alert] { color: #9f1239; }
.posted { background: #e5f7f0; }
.pending { background: #fff0df; color: #874208; }
article { border: 1px solid #dfe7ef; padding: 14px; border-radius: 12px; margin-top: 12px; }
ul { padding: 0; margin: 10px 0; list-style: none; }
.plans { background: #f3f7fc; border-radius: 12px; padding: 0 14px; }
.plans strong { color: #224d81; }
li { display: grid; grid-template-columns: minmax(0, 1fr) repeat(2, minmax(95px, 21%)); gap: 10px; align-items: center; padding: 10px 0; }
.plans li { grid-template-columns: minmax(0, 1fr) minmax(125px, 32%); }
li + li, article li { border-top: 1px solid #dfe7ef; }
.amount { text-align: right; font-variant-numeric: tabular-nums; }
.amount small { margin: 0; }
.confirm p { width: 100%; color: #874208; }
button { font: inherit; font-weight: 600; cursor: pointer; border-radius: 8px; padding: 9px 12px; }
button:not(.primary) { background: white; border: 1px solid #bacbd4; color: #08695e; }
button:not(.primary):enabled:hover { background: #edf6f6; border-color: #31867c; }
button:disabled { opacity: .6; cursor: default; }
@container (max-width: 500px) {
  .plans li { grid-template-columns: 1fr; gap: 4px; }
  article li { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px; }
  .product { grid-column: 1 / -1; }
  .amount { text-align: left; }
  .plans .amount { display: flex; flex-wrap: wrap; gap: 6px; align-items: baseline; }
}
</style>
