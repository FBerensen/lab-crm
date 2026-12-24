<template>
  <StatsDialog :title="person.name || person.username" :subtitle="'Личный вклад · ' + periodLabel(period)" @close="$emit('close')">
    <div class="summary">
      <div><small>Образцы</small><strong>{{ number(person.samples) }}</strong></div>
      <div><small>Личные этапы</small><strong>{{ number(totals.solo) }}</strong></div>
      <div><small>В команде</small><strong>{{ number(person.team) }}</strong></div>
      <div><small>Дни работы</small><strong>{{ number(person.work_days) }}</strong></div>
    </div>
    <p v-if="person.done">Чаще всего по карточкам — <strong>{{ mainStages(person) }}</strong>.</p>
    <p v-else>Выполненных этапов по карточкам за этот период нет.</p>
    <template v-if="person.done">
      <div class="legend"><span>Лично</span><span>В команде</span></div>
      <div class="breakdown">
        <div v-for="s in breakdown" :key="s.id">
          <div class="bar-label">
            <span>{{ s.title }}</span>
            <strong>{{ number(s.solo) }} + {{ number(s.team) }} = {{ number(s.all) }}</strong>
          </div>
          <div class="track" aria-hidden="true">
            <i :style="{width: share(s.solo, maximum) + '%'}"></i>
            <i :style="{width: share(s.team, maximum) + '%'}"></i>
          </div>
        </div>
      </div>
      <p v-if="totals.days">В среднем <strong>{{ number(totals.rate) }}</strong> личных этапов в день.
        Дней с личными этапами — {{ totals.days }}.</p>
    </template>
    <p>Зарегистрировано образцов — {{ person.registered }}. Неудачных попыток — {{ person.failed }}. Снято отметок — {{ person.removed }}.</p>
    <div v-if="totals.volume || totals.sharedVolume" class="volumes">
      <h3>Объёмы без кодов</h3>
      <p>В командном столбце указан результат всей группы. Личная доля неизвестна.</p>
      <div class="volume-row"><span>Этап</span><span>Лично</span><span>Вся группа</span></div>
      <div v-for="s in volumeRows" :key="s.id" class="volume-row">
        <span>{{ s.title }}</span>
        <b>{{ number(s.volume) }}</b><b>{{ number(s.sharedVolume) }}</b>
      </div>
    </div>
    <header ref="listTop">
      <h3>Выполненные работы <span v-if="activity">· {{ number(activity.total) }}</span></h3>
      <select v-model="stage" aria-label="Этап в журнале сотрудника" :disabled="busy" @change="load(1)">
        <option value="">Все этапы</option>
        <option v-for="s in stages" :key="s.id" :value="s.id">{{ s.title }}</option>
      </select>
    </header>
    <p v-if="busy" role="status">Загружаем записи…</p>
    <template v-else-if="activity">
      <p v-if="!activity.rows.length">Подходящих записей нет.</p>
      <article v-for="(row, i) of activity.rows" :key="i">
        <div>
          <strong>{{ stageNames[row.stage] }}</strong>
          <small>{{ formatTime(row.worked_on) }}</small>
        </div>
        <div>
          <template v-if="row.code">
            <strong>{{ row.code }}</strong>
            <small>{{ [row.crop, row.variety, row.catalog_number && 'ВИР ' + row.catalog_number].filter(Boolean).join(' · ') }}</small>
          </template>
          <strong v-else>{{ row.participants.length > 1 ? 'Вся группа' : 'Лично' }} · {{ number(row.quantity) }} без кодов</strong>
          <small>Исполнители — {{ row.participants.join(', ') }}</small>
          <small v-if="row.actor !== person.username">Автор записи · {{ row.actor }}</small>
        </div>
      </article>
      <StatsPager :result="activity" :busy="busy" @change="page => load(page, true)" />
    </template>
  </StatsDialog>
</template>
<script setup>
import { ref, computed, onMounted, nextTick } from 'vue'
import { fetchApi } from '../../services/api'
import { stages, formatTime } from './stages'
import { stageNames, mainStages, periodLabel, contribution, number, share } from './insights'
import StatsDialog from './StatsDialog.vue'
import StatsPager from './StatsPager.vue'

const props = defineProps({ person: Object, period: Object, initialStage: String })
defineEmits(['close'])
const stage = ref(props.initialStage || '')
const activity = ref(null)
const busy = ref(false)
const listTop = ref(null)
const totals = computed(() => contribution(props.person, ''))
const breakdown = computed(() => stages.map(s => ({ ...s, ...contribution(props.person, s.id) })))
const maximum = computed(() => Math.max(...breakdown.value.map(s => s.all)))
const volumeRows = computed(() => breakdown.value.filter(s => s.volume || s.sharedVolume))
async function load(page, scroll = false) {
  busy.value = true
  const query = new URLSearchParams({ ...props.period, person: props.person.id, stage: stage.value, page })
  try {
    activity.value = await fetchApi('/api/natcenter/stats/person/?' + query)
  } catch {
    // Ошибка отображается в общей панели приложения.
  } finally {
    busy.value = false
  }
  if (scroll) {
    await nextTick()
    listTop.value?.scrollIntoView({ block: 'start' })
  }
}
onMounted(() => load(1))
</script>
<style scoped>
@import './reports.css';
.summary { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-bottom: 12px; }
.summary div { background: #e9f6f3; padding: 12px; border-radius: 9px; }
.summary strong { color: #08695e; font-size: 23px; }
small { display: block; margin: 3px 0; }
header { margin: 22px 0 8px; scroll-margin-top: 114px; }
h3 { margin: 0; font-size: 16px; }
h3 span { color: #526576; font-weight: 400; }
select { padding: 8px 10px; font-size: 14px; background: white; border: 1px solid #bacbd4; border-radius: 8px; }
.legend, .bar-label { display: flex; align-items: center; gap: 16px; font-size: 13px; }
.legend { color: #526576; }
.legend span::before { content: ''; display: inline-block; height: 9px; width: 9px; border-radius: 100%; margin-right: 6px; }
.legend span:first-child::before, i:first-child { background: #078375; }
.legend span:last-child::before, i:last-child { background: #5485d4; }
.breakdown { display: grid; gap: 12px; margin: 14px 0; }
.bar-label { justify-content: space-between; }
.track { background: #edf2f6; display: flex; height: 9px; border-radius: 5px; overflow: hidden; margin-top: 5px; }
article { display: grid; grid-template-columns: 31% 1fr; gap: 10px; font-size: 14px; padding: 12px 0; border-top: 1px solid #d5e0e5; }
.volumes { background: #f3f7fa; border-radius: 10px; padding: 14px; }
.volume-row { font-size: 13px; display: grid; grid-template-columns: 2fr 1fr 1fr; gap: 8px; margin-top: 8px; text-align: right; }
.volume-row span:first-child { text-align: left; }
@media (max-width: 580px) {
  .summary { grid-template-columns: 1fr 1fr; }
  article { grid-template-columns: 1fr; gap: 5px; }
  article > div:first-child { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .volume-row { font-size: 12px; }
}
</style>
