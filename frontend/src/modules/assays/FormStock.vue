<template>
  <section class="auto-stock" aria-label="Расход из расчёта">
    <div v-if="receipt" class="line" role="status">
      <router-link :to="{ name: 'worklog', query: { expense: receipt.worklog } }">
        Журнал №{{ receipt.worklog }} · {{ receipt.posted ? 'Списано' : 'На подтверждении' }}
      </router-link>
      <button type="button" :disabled="saving" @click="emit('restart')">Следующий бланк</button>
    </div>
    <template v-else>
      <div class="line">
        <strong>Расход из расчёта</strong>
        <span v-if="!ready">Проверьте заполнение бланка</span>
        <span v-else-if="busy" role="status">Сверяем со складом…</span>
        <span v-else-if="error" class="warn" role="alert">{{ error }}</span>
        <button v-else type="button" :aria-expanded="expanded" @click="expanded = !expanded">
          {{ expanded ? 'Свернуть' : plan.warnings.size ? 'Проверить партии и факт' : 'Проверить и поправить' }} · {{ rows.length }}
        </button>
        <button type="button" :disabled="!ready || busy || saving" @click="reload()">Обновить</button>
        <button type="button" class="post" :disabled="saving || !ready || !prepared || !plan.valid" @click="submit">
          {{ preview?.can_post === false ? 'Рассчитать и отправить на подтверждение' : 'Рассчитать и списать' }}
        </button>
      </div>
      <p v-if="reset" class="warn">Бланк изменён. Факт обновлён по итогам бланка. Проверьте его перед списанием.</p>
      <template v-if="prepared">
        <p v-if="plan.warnings.size" class="warn">Проверьте строки расхода ({{ plan.warnings.size }}). Для исключения строки введите 0.</p>
        <p v-else-if="!plan.valid">Нет расхода. Для сохранения файла выберите «Без списания».</p>
        <p v-else>
          {{ preview.can_post ? 'К списанию' : 'На подтверждение' }} · {{ plan.debits.join('  /  ') }}
        </p>
        <div v-if="expanded" class="rows">
          <div class="entry headings"><b>Строка бланка</b><b>Итог, мкл</b><b>Факт, мкл</b><b>Партия и свободный остаток</b></div>
          <div v-for="row in rows" :key="row.label" class="entry">
            <strong>{{ row.label }}</strong>
            <span><span class="mobile">Итог, мкл · </span>{{ quantity(row.total) }}</span>
            <label>
              <span class="mobile">Факт, мкл</span>
              <input v-model.trim="row.actual" type="text" inputmode="decimal" maxlength="17" :disabled="saving"
                     :aria-label="'Факт, мкл · ' + row.label" />
            </label>
            <div>
              <button type="button" :disabled="saving" @click="pick = row.label">
                {{ row.lot ? row.lot.code + ' · ' + row.lot.name : 'Выбрать партию' }}
              </button>
              <small v-if="row.lot">Свободно {{ quantity(row.lot.free) }} {{ row.lot.unit }}</small>
            </div>
            <span v-if="plan.warnings.has(row.label)" class="warn reason">{{ plan.warnings.get(row.label) }}</span>
          </div>
          <div class="line">
            <button type="button" :disabled="saving" @click="restore">Вернуть расчётные значения</button>
            <small>CRM запомнит выбранные вами партии после сохранения. Ноль исключает строку.</small>
          </div>
        </div>
        <p v-if="plan.valid">Сохранятся файл в папке автора и новая запись в журнале. {{ preview.can_post ? 'Остатки изменятся сразу.' : 'Списание проведёт ответственный сотрудник.' }}</p>
      </template>
    </template>
    <StatsDialog v-if="pick" :title="pick" subtitle="Выбор партии" @close="pick = ''">
      <label>Найти по коду или названию
        <input v-model.trim="query" type="search" autofocus placeholder="Введите код или название" />
      </label>
      <p v-if="searchStatus" role="status">{{ searchStatus }}</p>
      <div class="choices">
        <button v-for="lot in lots" :key="lot.id" type="button" :disabled="!lot.usable" @click="choose(lot)">
          <strong>{{ lot.code }} · {{ lot.name }}</strong>
          <span>{{ lot.usable ? 'Свободно ' + quantity(lot.free) + ' ' + lot.unit : 'Партия недоступна' }}</span>
        </button>
      </div>
    </StatsDialog>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { fetchApi, postApi } from '../../services/api'
import { requestUid } from '../../services/requestUid'
import StatsDialog from '../natcenter/StatsDialog.vue'
import { quantity } from '../worklog/consumables'
import { project } from './stockLedger'

const props = defineProps({ source: String, getForm: Function, ready: Boolean, saving: Boolean, receipt: Object })
const emit = defineEmits(['issue', 'restart'])
const endpoint = '/api/worklog/form-stock/'
const expanded = ref(false)
const preview = ref(null)
const busy = ref(false)
const rows = ref([])
const error = ref('')
const reset = ref(false)
const pick = ref('')
const query = ref('')
const searchStatus = ref('')
const lots = ref([])
const plan = computed(() => project(rows.value))
const prepared = computed(() => !busy.value && !error.value && !!preview.value)
let uid = requestUid()
let links = new Map()
let version = 0
let timer

function restore() {
  rows.value.forEach(row => { row.actual = quantity(row.total) })
  reset.value = false
}

function reload(delay = 0) {
  const request = ++version
  clearTimeout(timer)
  busy.value = false
  error.value = ''
  preview.value = null
  if (!props.ready || props.receipt) return
  busy.value = true
  const previous = new Map(rows.value.map(row => [row.label, row]))
  timer = setTimeout(async () => {
    try {
      const data = await postApi(endpoint, { ...props.getForm(), links: Object.fromEntries(links) })
      if (request !== version) return
      rows.value = data.rows.map(row => {
        const old = previous.get(row.label)
        return { ...row, actual: old?.total === row.total ? old.actual : quantity(row.total) }
      })
      preview.value = data
      if (reset.value) expanded.value = true
    } catch (e) {
      if (request === version) error.value = e.message
    } finally {
      if (request === version) busy.value = false
    }
  }, delay)
}

watch(() => [props.source, props.ready, props.receipt], (current, old) => {
  if (old?.[2] && !props.receipt) {
    uid = requestUid()
    reset.value = false
    expanded.value = false
  } else if (rows.value.some(row => row.actual !== quantity(row.total))) reset.value = true
  rows.value = []
  // Сохраняем выбор партии при правке количеств, пока строка остаётся в бланке.
  const active = new Set(JSON.parse(props.source).filter(([, amount]) => amount > 0).map(([name]) => name.trim()))
  links = new Map([...links].filter(([name]) => active.has(name)))
  if (props.receipt) links.clear()
  pick.value = ''
  reload(350)
}, { immediate: true })
onBeforeUnmount(() => { clearTimeout(timer); version++ })

watch([pick, query], ([label, text], _, cleanup) => {
  lots.value = []
  if (!label) { query.value = ''; return }
  searchStatus.value = 'Ищем партии…'
  let valid = true
  const handle = setTimeout(async () => {
    try {
      const data = await fetchApi(endpoint + '?q=' + encodeURIComponent(text), { silent: true })
      if (!valid) return
      lots.value = data.lots
      searchStatus.value = data.lots.length ? '' : 'Подходящих партий нет'
    } catch (e) {
      if (valid) searchStatus.value = e.message
    }
  }, text ? 250 : 0)
  cleanup(() => { valid = false; clearTimeout(handle) })
})

function choose(lot) {
  links.set(pick.value, lot.id)
  pick.value = ''
  reload()
}

function submit() {
  if (!prepared.value || !plan.value.valid || props.saving || props.receipt) return
  emit('issue', { uid, revision: preview.value.revision, links: Object.fromEntries(links), changes: plan.value.changes })
}
</script>

<style scoped>
.auto-stock { margin-top: 12px; padding: 12px; background: #f3f8fb; border: 1px solid #d5e4ec; border-radius: 10px; font-size: 13px; color: #233750; overflow-wrap: anywhere; }
.line, .choices button { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
button, input { background: white; border: 1px solid #b9cfdf; border-radius: 7px; padding: 7px 10px; font: inherit; color: #18517a; max-width: 100%; }
button { cursor: pointer; text-align: left; }
button:hover:not(:disabled) { border-color: #22729c; }
button:disabled { opacity: .6; cursor: default; }
.post { margin-left: auto; font-weight: 650; color: white; border-color: #136951; background: #136951; }
p { margin: 8px 0 0; }
.warn { color: #97460e; }
.rows { margin: 10px 0; }
.entry { display: grid; align-items: center; gap: 6px 12px; grid-template-columns: 1.3fr 1fr 1fr 2.2fr; padding: 7px; background: white; border-bottom: 1px solid #e4ecf1; font-variant-numeric: tabular-nums; }
.headings { color: #4a6379; font-size: 12px; }
.rows .line { margin-top: 9px; }
small { display: block; font-size: 12px; color: #4a6379; margin-top: 3px; }
input { box-sizing: border-box; width: 100%; margin-top: 4px; }
.entry input { margin-top: 0; }
.reason { grid-column: 1/-1; }
.mobile { display: none; }
.choices { display: grid; gap: 7px; margin-top: 12px; }
.choices button { justify-content: space-between; }
@media screen and (prefers-reduced-motion: no-preference) {
  .rows, .auto-stock p, .choices { animation: enter-panel .16s ease-out; }
}
@media (max-width: 650px) {
  .entry { grid-template-columns: 1fr 1fr; }
  .entry > strong, .entry > div { grid-column: 1/-1; }
  .headings { display: none; }
  .mobile { display: inline; }
  .post { margin: 0; }
}
</style>
