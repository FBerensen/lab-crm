<template>
  <section class="choice" aria-label="Списание со склада">
    <div class="picker">
      <label for="expense-work">Расход со склада</label>
      <select id="expense-work" :value="workId || ''" :disabled="saving || fetching" @change="$emit('update:workId', Number($event.target.value) || null)">
        <option value="">Выберите запись</option>
        <option v-for="job in jobs" :key="job.id" :value="job.id">
          №{{ job.id }} · {{ job.operation }} · {{ formatTime(job.actual_day) }} · {{ job.task__title || 'Без задачи' }}
        </option>
      </select>
      <button v-if="workId" type="button" :disabled="loading || saving" @click="load">Обновить расход</button>
    </div>
    <p v-if="fetching" role="status">Загружаем записи…</p>
    <p v-else-if="!jobs.length">Для списания нужна ваша открытая <router-link to="/worklog">запись журнала</router-link> с планом или заявкой.</p>
    <p v-else-if="!workId">Выберите свою запись журнала, чтобы сохранить бланк и учесть расход одним нажатием.</p>
    <p v-if="loading" role="status">Проверяем остатки…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="data">
      <div class="summary">
        <b>{{ saved ? 'По сохранённому факту' : 'По плану задачи' }}</b>
        <span>{{ data.task }} · {{ data.actor }}</span>
      </div>
      <ul>
        <li v-for="row in rows" :key="row.id">
          <div>{{ row.name }} <small>{{ row.code }}</small></div>
          <strong>{{ row.total === '' ? 'Укажите факт' : row.total + ' ' + row.unit }}</strong>
          <small v-if="row.fromReserve !== '0'" class="held">Из резерва {{ row.fromReserve }} {{ row.unit }}</small>
          <small v-if="warning(row)" class="warn">{{ warning(row) }}</small>
        </li>
      </ul>
      <p v-if="data.changed || !valid" class="warn">Проверьте состав и укажите фактический расход.</p>
      <p v-else-if="data.can_post">Бланк сохранится в папке автора. Указанные количества сразу спишутся со склада.</p>
      <p v-else>Бланк сохранится. Расход спишется после подтверждения ответственным сотрудником.</p>
      <div class="actions">
        <button type="button" :disabled="saving" @click="editing = true">Поправить факт</button>
        <button type="button" class="primary" :disabled="saving || !ready || !valid || data.changed"
                @click="$emit('issue', { worklog: data.id, revision: data.revision })">
          {{ data.can_post ? 'Рассчитать и списать' : 'Рассчитать и отправить на подтверждение' }}
        </button>
      </div>
      <p v-if="!ready" class="warn">Проверьте заполнение бланка перед сохранением.</p>
    </template>
    <ConsumablesDialog v-if="editing" :work-id="workId" draft-only @close="closeEditor" />
  </section>
</template>

<script setup>
import { computed, ref, shallowRef, watch } from 'vue'
import { fetchApi } from '../../services/api'
import { formatTime } from '../natcenter/stages'
import { prepareRow, split, warning } from '../worklog/consumables'
import ConsumablesDialog from '../worklog/ConsumablesDialog.vue'

const props = defineProps({ workId: Number, saving: Boolean, ready: Boolean })
defineEmits(['update:workId', 'issue'])
const data = shallowRef(null)
const error = ref('')
const loading = ref(false)
const editing = ref(false)
const jobs = shallowRef([])
const fetching = ref(false)
let sequence = 0

const saved = computed(() => Boolean(data.value?.has_lines || data.value?.saved_by))
const rows = computed(() => data.value?.rows.map(r => prepareRow(r, saved.value)) || [])
const valid = computed(() => rows.value.every(split) && rows.value.some(r => r.total !== '0'))

async function load() {
  const request = ++sequence
  data.value = null
  error.value = ''
  loading.value = Boolean(props.workId)
  if (!props.workId) return
  try {
    const sheet = await fetchApi('/api/worklog/' + props.workId + '/consumables/', { silent: true })
    if (request !== sequence) return
    if (sheet.assay_id || sheet.posted || !sheet.editable) {
      error.value = 'Запись уже использована или закрыта. Выберите другую запись.'
    } else data.value = sheet
  } catch (e) {
    if (request === sequence) error.value = e.message
  } finally {
    if (request === sequence) loading.value = false
  }
}

function closeEditor() {
  editing.value = false
  load()
}

watch(() => props.workId, async id => {
  if (id) return load()
  sequence++
  loading.value = false
  data.value = null
  fetching.value = true
  error.value = ''
  try {
    const result = await fetchApi('/api/assays/?expenses=1', { silent: true })
    jobs.value = result.expenses || []
  } catch (e) {
    error.value = e.message
  } finally { fetching.value = false }
}, { immediate: true })
</script>

<style scoped>
.choice { border-top: 1px solid #dfe7ef; padding: 12px 0 0; margin-top: 12px; font-size: 14px; color: #173044; }
.picker, .summary, .actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
label { font-weight: 600; }
select { min-width: 0; flex: 1; background: white; }
select, button { font: inherit; border-radius: 8px; padding: 9px 12px; }
select, button:not(.primary) { border: 1px solid #b9ccd5; }
button:not(.primary) { background: white; color: #08695e; }
button { cursor: pointer; font-weight: 600; }
button:disabled { opacity: .6; cursor: default; }
p, small { color: #526576; font-size: 13px; line-height: 1.5; }
p { margin: 8px 0 0; }
a { color: #08695e; }
.summary { margin-top: 12px; color: #245181; }
ul { padding: 0 14px; background: #f3f7fc; list-style: none; border-radius: 10px; margin: 8px 0; }
li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2px 12px; padding: 9px 0; overflow-wrap: anywhere; }
li + li { border-top: 1px solid #dae4ed; }
strong { font-variant-numeric: tabular-nums; }
.warn, .held { grid-column: 1 / -1; }
.held { text-align: right; }
[role=alert], .warn { color: #994009; }
.actions { justify-content: flex-end; margin-top: 12px; }
@media (max-width: 600px) {
  select { flex-basis: 100%; }
  .actions button { width: 100%; }
}
</style>
