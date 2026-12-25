<template>
  <section class="card annual" aria-labelledby="annual-title" :aria-busy="loading">
    <header>
      <h3 id="annual-title"><UiIcon name="goal" />Годовой план · Выделение ДНК</h3>
      <div class="actions">
        <select v-model.number="year" aria-label="Год плана" :disabled="loading" @change="load(year)">
          <option v-for="item in years" :key="item" :value="item">{{ item }}</option>
        </select>
        <button type="button" class="edit" :disabled="loading || !plan" @click="editing = true">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor"
               stroke-width="2" stroke-linejoin="round" aria-hidden="true">
            <path d="M15 5l4 4M4 16L17 3a2.8 2.8 0 0 1 4 4L8 20l-5 1z" />
          </svg>
          {{ plan && !plan.target ? 'Задать план' : 'Изменить план' }}
        </button>
      </div>
    </header>
    <div v-if="loading" class="message" role="status">Загружаем план…</div>
    <div v-else-if="error" class="message" role="alert">
      {{ error }} <button type="button" @click="load(year)">Повторить</button>
    </div>
    <template v-else-if="plan">
      <div class="overview">
        <div class="summary">
          <div class="ring" :title="percentage">
            <svg viewBox="0 0 110 110" aria-hidden="true">
              <circle cx="55" cy="55" r="48" class="rim" />
              <circle v-if="progress" cx="55" cy="55" r="48" class="arc" pathLength="100"
                      stroke-linecap="round" :stroke-dasharray="Math.min(progress, 100) + ' 100'" />
            </svg>
            <strong>{{ progress > 999 ? '>999%' : percentage }}</strong>
          </div>
          <div class="numbers">
            <span>Выполнено по карточкам</span>
            <div class="amount">
              <strong>{{ format(plan.done) }}</strong>
              <span v-if="plan.target">из {{ format(plan.target) }}</span>
            </div>
            <span v-if="!plan.target">План ещё не задан</span>
            <span v-else-if="plan.done < plan.target">Осталось <b>{{ format(plan.target - plan.done) }}</b></span>
            <span v-else-if="plan.done > plan.target">Сверх плана <b>{{ format(plan.done - plan.target) }}</b></span>
            <b v-else>План выполнен</b>
          </div>
        </div>
        <ol class="chart" :class="{ dense: peak >= 1000 }" :aria-label="'Выделение ДНК по месяцам за ' + year + ' год'">
          <li v-for="(count, i) in plan.monthly" :key="months[i]" :style="{ '--i': i }"
              :aria-label="months[i] + ' — ' + count" :title="months[i] + ' — ' + format(count)">
            <div class="plot">
              <div :class="['column', { empty: !count }]" :style="{ height: count / peak * 100 + '%' }">
                <b>{{ count }}</b>
              </div>
            </div>
            <span>{{ months[i].slice(0, 3) }}</span>
          </li>
        </ol>
      </div>
      <ul v-if="plan.crops.length" class="crops" aria-label="Выполнение плана по культурам">
        <li v-for="row in plan.crops" :key="row.crop">
          <div><strong>{{ row.crop }}</strong><span>{{ format(row.done) }} из {{ format(row.target) }}</span></div>
          <progress :value="Math.min(row.done, row.target)" :max="row.target" :aria-label="row.crop" />
        </li>
      </ul>
      <EditGoalDialog v-if="editing" :plan="plan" @close="editing = false" @saved="saved" @reload="reload" />
    </template>
  </section>
</template>

<script setup>
import { computed, defineAsyncComponent, ref, shallowRef } from 'vue'
import { fetchApi } from '../../services/api'
import UiIcon from '../../components/UiIcon.vue'

const EditGoalDialog = defineAsyncComponent(() => import('./EditGoalDialog.vue'))
const props = defineProps({ initial: { type: Object, required: true } })

const years = Array.from({ length: 101 }, (_, i) => 2100 - i)
const months = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
  'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь']
const format = new Intl.NumberFormat('ru-RU').format
const year = ref(props.initial.year)
const plan = shallowRef(props.initial)
const loading = ref(false)
const editing = ref(false)
const error = ref('')
const peak = computed(() => Math.max(1, ...plan.value.monthly))
const progress = computed(() => plan.value.target ? 100 * plan.value.done / plan.value.target : 0)
const percentage = computed(() => {
  if (!plan.value.target) return '—'
  if (progress.value > 0 && progress.value < 0.1) return '<0,1%'
  if (progress.value > 99.9 && progress.value < 100) return '>99,9%'
  return progress.value.toLocaleString('ru-RU', { maximumFractionDigits: 1 }) + '%'
})

async function load(selected) {
  loading.value = true
  error.value = ''
  try {
    plan.value = await fetchApi('/api/natcenter/goals/' + (selected ? '?year=' + selected : ''), { silent: true })
    year.value = plan.value.year
  } catch (e) {
    plan.value = null
    error.value = e.message
  } finally {
    loading.value = false
  }
}

function saved(result) {
  plan.value = result
  editing.value = false
}

function reload() {
  editing.value = false
  load(year.value)
}

</script>

<style scoped>
.annual { box-sizing: border-box; container-type: inline-size; font-variant-numeric: tabular-nums; }
header, .actions, button, .summary, .amount { display: flex; align-items: center; gap: 8px; }
header { justify-content: space-between; flex-wrap: wrap; gap: 12px; margin-bottom: 18px; }
h3 { display: flex; align-items: center; gap: 9px; margin: 0; }
h3 .ui-icon { color: #087c71; width: 22px; height: 22px; }
button, select {
  font: inherit; font-size: 14px; height: 36px; border: 1px solid #bacbd4; border-radius: 8px;
  padding: 0 10px; background: white; color: #102537; cursor: pointer;
}
.edit { color: #08695e; font-weight: 600; }
button:enabled:hover { background: #edf6f6; border-color: #31867c; }
button:disabled, select:disabled { opacity: .6; cursor: default; }
.message { display: flex; align-items: center; justify-content: center; gap: 12px; font-size: 14px; min-height: 120px; }
.overview { display: grid; grid-template-columns: minmax(320px, 36%) minmax(0, 1fr); gap: 24px; align-items: center; }
.summary {
  color: #fff; gap: clamp(14px, 2cqw, 28px); justify-content: center; min-height: 120px;
  padding: 16px; border-radius: 13px;
  background: repeating-radial-gradient(circle at 110% 145%, transparent 0 13px, #bbfff516 13px 14px, transparent 14px 21px) bottom right / 42% 100% no-repeat,
              linear-gradient(115deg, #102d43, #0d565c 83%, #11696c);
}
.ring { width: clamp(100px, 11cqw, 124px); aspect-ratio: 1; position: relative; flex: none; display: grid; place-items: center; }
.ring svg { position: absolute; width: 100%; transform: rotate(-90deg); fill: none; stroke-width: 9px; }
.rim { stroke: #ffffff2e; }
.arc { stroke: #63f4cc; }
.ring strong { font-size: clamp(19px, 2.2cqw, 23px); letter-spacing: -.5px; }
.numbers { display: grid; gap: 6px; color: #d3ebe9; font-size: 13px; overflow-wrap: anywhere; min-width: 0; }
.numbers b { color: #84ffe0; }
.amount { align-items: baseline; flex-wrap: wrap; gap: 2px 6px; font-size: 15px; }
.amount strong { color: white; font-size: 34px; letter-spacing: -.9px; }
ul, ol { margin: 0; padding: 0; list-style: none; }
.chart {
  display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); font-size: 12px; color: #475569; text-align: center;
}
.chart li { padding-top: 21px; }
.plot {
  height: 100px; background: repeating-linear-gradient(to bottom, #eaf0f3 0 1px, transparent 1px 33.333%);
  display: flex; align-items: end; justify-content: center; border-bottom: 1px solid #c8d7e0; margin-bottom: 8px;
}
.column {
  position: relative; min-height: 3px; width: min(60%, 36px);
}
.column::before {
  content: ''; position: absolute; inset: 0; background: linear-gradient(#427eee, #345dc7);
  border-radius: 6px 6px 0 0; transform-origin: bottom;
}
.column b { position: absolute; bottom: calc(100% + 4px); left: 50%; transform: translateX(-50%); color: #205679; }
.chart li:hover .column:not(.empty)::before { background: #087c71; }
.empty::before { background: #c9dbe5; }
.empty b { font-weight: 400; color: #64748b; }
.crops {
  border-top: 1px solid #e1e9ee; margin-top: 20px; padding-top: 16px;
  display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: 14px 28px;
}
.crops li div { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 4px 12px; font-size: 13px; overflow-wrap: anywhere; }
.crops span { color: #475569; }
progress { display: block; width: 100%; height: 7px; margin-top: 7px; accent-color: #08796d; }
@container (max-width: 740px) {
  .overview { grid-template-columns: 1fr; gap: 16px; }
  .summary { min-height: 0; }
}
@container (max-width: 420px) {
  header { margin-bottom: 14px; }
  .summary { gap: 10px; padding: 12px; }
  .ring { width: 35%; }
  .ring strong { font-size: clamp(15px, 6cqw, 19px); }
  .numbers { font-size: 12px; }
  .actions { justify-content: space-between; width: 100%; }
  .chart { font-size: clamp(9px, 3cqw, 11px); }
  .dense .column b { writing-mode: vertical-rl; transform: translateX(-50%) rotate(180deg); }
  .dense li { padding-top: 40px; }
}
@media screen and (prefers-reduced-motion: no-preference) {
  .column:not(.empty)::before { animation: rise .34s cubic-bezier(.22,.74,.3,1) calc(var(--i) * 16ms) backwards; }
  .column:not(.empty) b { animation: appear .18s ease-out calc(180ms + var(--i) * 16ms) backwards; }
  .ring { animation: reveal .4s ease-out; }
  @keyframes rise { from { transform: scaleY(0); } }
  @keyframes reveal { from { opacity: 0; transform: scale(.88); } }
}
@media print {
  .actions { display: none; }
  .summary, .numbers, .amount strong, .numbers b { color: #102537; background: white; }
  .rim { stroke: #d5e0e5; }
  .arc { stroke: #087c71; }
}
</style>
