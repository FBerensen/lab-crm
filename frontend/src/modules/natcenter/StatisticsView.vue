<template>
  <section :aria-busy="loading">
    <header>
      <h2>Статистика Наццентра</h2>
      <small v-if="data" class="timezone"><UiIcon name="clock" />{{ data.timezone }}</small>
    </header>
    <AnnualGoal v-if="initialPlan" :initial="initialPlan" />
    <ProgressOverview v-if="progress" :progress="progress" @select="selection = $event" />
    <div class="period">
      <div>
        <h2>Работа за период</h2>
        <small v-if="data" aria-live="polite">{{ periodLabel(period) }}</small>
      </div>
      <ReportPeriod :loading="loading" @change="load" />
    </div>
    <p v-if="loading" role="status">Загружаем сводку…</p>
    <template v-if="data && totals && progress">
      <div class="cards">
        <div><span>Новые образцы</span><strong>{{ number(data.totals.registered) }}</strong></div>
        <div><span>С выполненными этапами</span><strong>{{ number(data.totals.samples) }}</strong></div>
        <button class="finished" :disabled="!progress.counts.finished || loading"
                @click="selection = { filter: 'finished', title: 'Полностью завершены' }">
          <span>Полностью завершены <span v-if="progress.counts.finished" aria-hidden="true">↗</span></span>
          <strong>{{ number(progress.counts.finished) }}</strong>
        </button>
        <div><span>Этапы по карточкам</span><strong>{{ number(data.totals.done) }}</strong></div>
        <div><span>Человеко-дни</span><strong>{{ number(data.totals.work_days) }}</strong></div>
      </div>
      <section class="card output">
        <h3>Выполненные этапы</h3>
        <div class="volumes">
          <div v-for="s in stages" :key="s.id">
            <strong>{{ s.title }}</strong>
            <div class="line"><i :style="{width: share(data.totals[s.id], maximum) + '%' }"></i></div>
            <span>По карточкам <b>{{ number(data.totals[s.id]) }}</b></span>
            <span>Без кодов <b>{{ number(totals.totals[s.id]) }}</b></span>
          </div>
        </div>
        <p>График показывает этапы по карточкам. Объёмы без кодов указаны отдельно, поскольку одни и те же образцы могут встречаться в обоих журналах.</p>
      </section>
      <StaffContribution :rows="data.rows" :totals="data.totals" :period="period" />
      <section class="card">
        <h3>Командные этапы по карточкам · {{ number(data.totals.team) }}</h3>
        <p>Каждый этап учтён один раз. В составе команды указаны только исполнители.</p>
        <TeamTable :teams="data.teams" label="Командные этапы" />
      </section>
      <section class="card">
        <h3>Общий объём без кодов образцов</h3>
        <p>Каждая запись учтена один раз на всю группу.</p>
        <TeamTable :teams="totals.teams" label="Объём по составу группы" />
        <p v-if="totals.teams.length" class="total">Всего по записям без кодов — {{ number(totals.totals.done) }}</p>
      </section>
      <SampleStatsDialog v-if="selection" :selection="selection" :period="period" @close="selection = null" />
    </template>
  </section>
</template>
<script setup>
import { computed, defineAsyncComponent, onMounted, ref, shallowRef } from 'vue'
import { fetchApi } from '../../services/api'
import { stages } from './stages'
import { number, share, periodLabel } from './insights'
import ReportPeriod from './ReportPeriod.vue'
import AnnualGoal from './AnnualGoal.vue'
import TeamTable from './TeamTable.vue'
import ProgressOverview from './ProgressOverview.vue'
import StaffContribution from './StaffContribution.vue'
import UiIcon from '../../components/UiIcon.vue'

const SampleStatsDialog = defineAsyncComponent(() => import('./SampleStatsDialog.vue'))

const loading = ref(false)
const data = shallowRef(null)
const totals = shallowRef(null)
const progress = shallowRef(null)
const initialPlan = shallowRef(null)
const selection = ref(null)
const period = computed(() => ({ start: data.value.start, end: data.value.end }))
const maximum = computed(() => Math.max(...stages.map(s => data.value.totals[s.id])))

async function load(dates = {}) {
  if (loading.value) return
  loading.value = true
  const query = new URLSearchParams(dates)
  if (initialPlan.value) query.set('plan', '0')
  try {
    const result = await fetchApi('/api/natcenter/dashboard/?' + query)
    if (result.plan) initialPlan.value = result.plan
    data.value = result.stats
    totals.value = result.work
    progress.value = result.progress
  } catch {
    // Ошибка загрузки отображается в общей панели приложения.
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>
<style scoped>
@import './reports.css';
.timezone { display: inline-flex; align-items: center; gap: 6px; }
.timezone .ui-icon { width: 15px; height: 15px; }
.period { margin: 28px 0 16px; display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.period h2 { margin-bottom: 6px; }
.cards div, button.finished { display: flex; flex-direction: column; justify-content: space-between; }
button.finished { flex: 1 1 120px; border: 1px solid #a1d9cd; border-radius: 12px; padding: 16px; text-align: left; background: #e6f5f1; }
button.finished:hover:enabled { background: #d3efe9; }
button.finished:disabled { opacity: 1; }
.finished span span { display: inline; }
.volumes { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 24px; margin-top: 16px; }
.volumes strong { font-size: 14px; }
.volumes span { display: flex; align-items: center; justify-content: space-between; color: #435568; font-size: 13px; margin: 6px 0; gap: 6px; }
.line { height: 8px; border-radius: 5px; background: #e6edf4; margin: 12px 0; }
.line i { display: block; height: 100%; background: #4676dc; border-radius: inherit; }
@media screen and (prefers-reduced-motion: no-preference) {
  .line i { transform-origin: left; animation: expand-track .42s ease-out; }
  .finished:enabled:hover { transform: translateY(-2px); }
}
.output p { font-size: 13px; margin: 12px 0 0; }
.total { color: #08695e; font-weight: 600; margin: 16px 0 0; }
@media (max-width: 1050px) {
  .volumes { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .cards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 600px) {
  .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  button.finished { padding: 12px; }
  .cards div:last-child { grid-column: 1 / -1; flex-direction: row; align-items: center; }
  .cards div:last-child strong { margin-top: 0; }
}
@media (max-width: 400px) {
  .volumes { grid-template-columns: 1fr; }
}
</style>
