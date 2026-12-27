<template>
  <StatsDialog title="Расходники" :subtitle="'Журнал работ · №' + workId" @close="$emit('close')">
    <div class="usage" :aria-busy="busy">
      <template v-if="sheet">
        <h3>{{ sheet.operation }}</h3>
        <p class="meta">{{ [sheet.task, sheet.actor, formatTime(sheet.day)].filter(Boolean).join(' · ') }}</p>
        <p v-if="sheet.assay_id" class="meta">Связано с бланком №{{ sheet.assay_id }}</p>
        <div class="scope">
          <div>
            <strong v-if="sheet.size">{{ sheet.samples }} из {{ sheet.size }} проб задачи</strong>
            <strong v-else>На всю работу</strong>
            <small v-if="sheet.samples > 1">Одна заявка на всю группу</small>
          </div>
          <span v-if="sheet.posted" class="badge done">Списано</span>
          <span v-else-if="editing" class="badge draft">Проверка факта</span>
          <span v-else class="badge draft">{{ sheet.has_lines ? 'На подтверждении' : 'Без списания' }}</span>
        </div>

        <p v-if="sheet.changed && !sheet.posted" class="warn">Состав работы изменился. Перед списанием нужно заново сверить и сохранить факт.</p>
        <p v-if="editing" class="meta">Укажите, сколько ушло на эту работу. Если позицию не использовали, поставьте 0.</p>
        <p v-else-if="!sheet.rows.length">Для этой работы нет плана или строк расхода.</p>
        <p v-else-if="!sheet.has_lines && !sheet.saved_by">Автор записи или руководитель должен сохранить факт перед списанием.</p>

        <form @submit.prevent="save">
          <section v-for="row in rows" :key="row.id" class="line">
            <div class="product">
              <strong>{{ row.name }}</strong>
              <small>{{ row.code }}</small>
              <small v-if="editing && row.plan">
                План {{ quantity(row.plan) }} {{ row.unit }}
                <template v-if="row.distribution === 'share' && sheet.size"> × {{ sheet.samples }} / {{ sheet.size }}</template>
                <template v-else> на всю задачу</template>
              </small>
              <small v-if="editing && row.plan && (+row.spent || +row.pending)">
                Списано {{ quantity(row.spent) }} · В других заявках {{ quantity(row.pending) }} · Осталось {{ quantity(row.remaining) }}
              </small>
              <small v-if="editing && row.suggested == null && row.plan">Пробы не выбраны. Введите факт вручную.</small>
              <small v-if="!sheet.posted">
                Свободно {{ quantity(row.available) }} {{ row.unit }}<template v-if="+row.reserve"> · Резерв задачи {{ quantity(row.reserve) }}</template>
              </small>
            </div>
            <div class="amount">
              <small>Расчёт</small>
              <strong v-if="reference(row) != null">{{ quantity(reference(row)) }} {{ row.unit }}</strong>
              <span v-else>—</span>
              <button v-if="editing && row.suggested != null && quantity(stockValue(row)) !== quantity(row.suggested)"
                      type="button" class="reset" :disabled="busy" @click="resetTotal(row)">По расчёту</button>
            </div>
            <div class="amount actual">
              <template v-if="editing">
                <small class="unit">
                  Факт<template v-if="!row.units.length">, {{ row.unit }}</template>
                  <select v-else :aria-label="'Единица · ' + row.name" :value="row.inputUnit"
                          :disabled="busy || (row.total !== '' && !split(row))" @change="changeUnit(row, $event.target.value)">
                    <option v-for="unit in row.units" :key="unit">{{ unit }}</option>
                  </select>
                </small>
                <input :inputmode="row.counted ? 'numeric' : 'decimal'" :aria-label="'Факт · ' + row.name"
                       :value="row.total" :disabled="busy" required @input="setTotal(row, $event.target.value)" />
                <small v-if="row.inputUnit !== row.unit && stockValue(row) != null" class="converted">
                  = {{ quantity(stockValue(row)) }} {{ row.unit }}
                </small>
                <label v-if="+row.reserve || +row.fromReserve">
                  <small>Из резерва, {{ row.inputUnit }}</small>
                  <input v-model="row.fromReserve" :inputmode="row.counted ? 'numeric' : 'decimal'"
                         :aria-label="'Из резерва · ' + row.name" :disabled="busy" required />
                </label>
              </template>
              <template v-else>
                <small>{{ sheet.posted ? 'Списано' : 'Факт' }}</small>
                <strong v-if="sheet.has_lines || sheet.saved_by">{{ quantity(row.total) }} {{ row.unit }}</strong>
                <span v-else>—</span>
                <small v-if="+row.reserved">Из резерва {{ quantity(row.reserved) }}</small>
              </template>
              <small v-if="delta(row)" :class="delta(row).startsWith('+') ? 'warn' : 'good'">
                {{ delta(row) }} {{ row.unit }}
              </small>
            </div>
            <div v-if="!sheet.posted && warning(row)" class="warn line-note">{{ warning(row) }}</div>
          </section>

          <p v-if="sheet.saved_by && !editing" class="meta">Факт сохранил {{ sheet.saved_by }} · {{ formatTime(sheet.saved_at) }}</p>
          <p v-if="sheet.posted" class="good">Провёл {{ sheet.posted_by }} · {{ formatTime(sheet.posted_at) }}</p>
          <p v-else-if="notice" role="status" class="good">{{ notice }}</p>
          <div v-if="editing" class="actions">
            <small>Сохранение не меняет остатки.</small>
            <button type="button" :disabled="busy" @click="cancel">Отмена</button>
            <button class="primary" :disabled="busy || stale || invalid">Сохранить факт</button>
          </div>
        </form>

        <template v-if="!editing && !sheet.posted">
          <p v-if="sheet.closed">Работа закрыта для изменения расходов.</p>
          <p v-else-if="!sheet.approvable && sheet.has_lines && !sheet.changed">Для списания требуется подтверждение ответственного сотрудника.</p>
          <div v-if="confirming" class="confirmation">
            <strong>Списать указанный факт со склада?</strong>
            <p>Остатки уменьшатся сразу по всем строкам этой работы. Исправить проведённую заявку нельзя.</p>
            <div class="actions">
              <button type="button" :disabled="busy" @click="confirming = false">Отмена</button>
              <button type="button" class="primary" :disabled="busy" @click="post">Подтвердить списание</button>
            </div>
          </div>
          <div v-else class="actions">
            <button v-if="sheet.editable" type="button" :disabled="busy || stale" @click="edit">Изменить факт</button>
            <button v-if="sheet.approvable && !draftOnly" type="button" class="primary" :disabled="busy || stale" @click="confirming = true">Провести расход</button>
            <button v-if="draftOnly" type="button" class="primary" :disabled="busy" @click="$emit('close')">К бланку</button>
          </div>
        </template>
      </template>
      <p v-if="busy" role="status">Обновляем данные…</p>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <button v-if="error" type="button" :disabled="busy" @click="load()">Обновить расчёт</button>
    </div>
  </StatsDialog>
</template>

<script setup>
import { computed, onMounted, ref, shallowRef } from 'vue'
import { fetchApi, postApi } from '../../services/api'
import { formatTime } from '../natcenter/stages'
import StatsDialog from '../natcenter/StatsDialog.vue'
import { changeUnit, difference, prepareRow, quantity, resetTotal, setTotal, split, stockValue, warning } from './consumables'

const props = defineProps({ workId: { type: Number, required: true }, draftOnly: Boolean })
const emit = defineEmits(['close', 'changed'])
const endpoint = '/api/worklog/' + props.workId + '/consumables/'
const sheet = shallowRef(null)
const rows = ref([])
const busy = ref(false)
const confirming = ref(false)
const editing = ref(false)
const notice = ref('')
const error = ref('')
const stale = ref(false)
const items = computed(() => rows.value.map(split))
const invalid = computed(() => items.value.includes(null))
const reference = row => sheet.value.from_form || (!editing.value && sheet.value.saved_by) ? row.baseline : row.suggested

function delta(row) {
  if (!editing.value && !sheet.value.has_lines && !sheet.value.saved_by) return ''
  return difference(row, reference(row))
}

function edit() {
  error.value = notice.value = ''
  editing.value = true
}

function cancel() {
  if (!sheet.value.has_lines && !sheet.value.saved_by) return emit('close')
  editing.value = false
  rows.value = sheet.value.rows.map(r => prepareRow(r, true))
  if (!stale.value) error.value = ''
}

async function load(message = '') {
  busy.value = true
  error.value = ''
  confirming.value = false
  try {
    const data = await fetchApi(endpoint, { silent: true })
    sheet.value = data
    stale.value = false
    const saved = Boolean(data.has_lines || data.saved_by)
    rows.value = data.rows.map(r => prepareRow(r, saved || !data.editable))
    editing.value = data.editable && !saved
    notice.value = message
  } catch (e) {
    stale.value = true
    error.value = e.message
  } finally { busy.value = false }
}

async function submit(action, extra) {
  if (busy.value || stale.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    const result = await postApi(endpoint, { action, revision: sheet.value.revision, ...extra })
    emit('changed')
    await load(result.saved ? 'Факт сохранён. Остатки на складе не изменились.' : '')
  } catch (e) {
    confirming.value = false
    stale.value = e.status !== 400
    error.value = e.message
  } finally { busy.value = false }
}

function save() {
  if (editing.value && !invalid.value) submit('save', { items: items.value })
}

function post() {
  if (confirming.value) submit('post', {})
}

onMounted(() => load())
</script>

<style scoped>
.usage { font-size: 14px; line-height: 1.45; color: #173044; }
h3 { margin: 0; font-size: 18px; }
p { margin: 5px 0 12px; }
small, .meta { display: block; font-size: 13px; color: #526576; }
.scope, .actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.scope { justify-content: space-between; background: #f0f6fc; border-radius: 12px; padding: 12px 14px; margin-bottom: 12px; }
.scope strong { color: #235284; }
.done { color: #076156; background: #d7f3e8; }
.draft { background: white; color: #235284; border: 1px solid #c9daeb; }
.line { display: grid; grid-template-columns: minmax(0, 1fr) 116px 144px; align-items: start; gap: 8px 16px;
  padding: 14px 0; border-top: 1px solid #dde7ee; }
.line:last-of-type { margin-bottom: 12px; border-bottom: 1px solid #dde7ee; }
.product strong { font-size: 15px; }
.product small { margin-top: 3px; }
.amount { text-align: right; font-variant-numeric: tabular-nums; }
.amount strong { font-size: 17px; line-height: 2.2; }
.actual strong, .good { color: #08695e; }
.unit { display: flex; justify-content: flex-end; align-items: center; gap: 6px; }
.converted { color: #225484; font-weight: 600; }
select { padding: 3px 4px; background: #edf7f6; color: #095e56; border: 1px solid #b2d8d1; border-radius: 6px; font: inherit; }
.warn { color: #904506; }
.line-note { grid-column: 1 / -1; font-size: 13px; }
label { display: block; }
input { font: inherit; font-size: 16px; font-weight: 600; padding: 8px; border-radius: 8px; color: #0e4d48;
  border: 1px solid #87bcb6; text-align: right; width: 100%; box-sizing: border-box; margin: 2px 0; }
input:focus { outline: 3px solid #c5ece6; border-color: #087469; }
button:not(.primary) { border: 1px solid #bacbd4; border-radius: 9px; color: #08695e; padding: 11px 14px; background: white; font: inherit; cursor: pointer; }
button.reset { display: block; margin-left: auto; font-size: 13px; padding: 0; text-decoration: underline; border: 0; }
button:disabled { opacity: .6; cursor: default; }
button:not(.primary):enabled:hover { background: #edf6f6; }
.actions { justify-content: flex-end; }
.actions small { margin-right: auto; }
.confirmation { background: #fff7eb; padding: 14px; border-radius: 12px; color: #79430f; }
@media (max-width: 580px) {
  .line { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 8px; }
  .product { grid-column: 1 / -1; }
  .amount { text-align: left; }
  .unit { justify-content: flex-start; }
  button.reset { margin: 0; }
  .actions small { width: 100%; }
}
</style>
