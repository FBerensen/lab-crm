<template>
  <section class="card staff">
    <h3>Вклад сотрудников</h3>
    <p v-if="!rows.length">За выбранный период записей нет.</p>
    <template v-else>
      <p>Нажмите на имя, чтобы увидеть работы по датам и образцам. Для сравнения темпа выберите один этап.</p>
      <div class="tools">
        <label>Сотрудник
          <input v-model="search" type="search" placeholder="Имя или логин" />
        </label>
        <label>Этап
          <select v-model="stage" name="comparison-stage">
            <option value="">Все этапы</option>
            <option v-for="s in stages" :key="s.id" :value="s.id">{{ s.title }}</option>
          </select>
        </label>
        <label>Сортировка по убыванию
          <select v-model="sort" name="comparison-sort">
            <option value="all">Всего этапов</option>
            <option value="rate">Личных этапов за день</option>
            <option value="solo">Личные этапы</option>
            <option value="team">Участие в команде</option>
            <option value="volume">Личный объём без кодов</option>
          </select>
        </label>
      </div>
      <p v-if="!comparison.length" role="status">При таких условиях сотрудников нет.</p>
      <div v-else class="comparison">
        <div class="row heading" aria-hidden="true">
          <span>Сотрудник</span>
          <span>{{ metricLabel }}</span>
          <span>Лично</span>
          <span>В команде</span>
          <span>Дни с личными этапами</span>
          <span>Лично за день</span>
        </div>
        <button v-for="r in comparison" :key="r.person.id" class="row" type="button" aria-haspopup="dialog"
                :aria-label="'Личный вклад · ' + (r.person.name || r.person.username) + ' · ' + r.person.username"
                @click="selected = r.person">
          <div class="identity">
            <span class="avatar" aria-hidden="true">{{ initials(r.person) }}</span>
            <div>
              <strong>{{ r.person.name || r.person.username }} <span aria-hidden="true">›</span></strong>
              <small v-if="r.person.name">{{ r.person.username }}</small>
            </div>
          </div>
          <div class="chart">
            <small>{{ metricLabel }}</small>
            <div class="track" aria-hidden="true"><i :style="{width: share(r[sort], peak) + '%'}"></i></div>
            <b>{{ r[sort] == null ? '—' : number(r[sort]) }}</b>
          </div>
          <div><small>Лично</small>{{ number(r.solo) }}</div>
          <div><small>В команде</small>{{ number(r.team) }}</div>
          <div><small>Дни с личными этапами</small>{{ number(r.days) }}</div>
          <div><small>Лично за день</small>{{ r.rate == null ? '—' : number(r.rate) }}</div>
        </button>
      </div>
      <p class="note">Темп — число личных этапов по карточкам, делённое на дни с такой работой. Прочерк означает, что личных отметок нет. Время, сложность работы и доли участников команды в журнале не фиксируются.</p>
      <details>
        <summary>Все показатели за период</summary>
        <p>По карточкам каждый исполнитель получает одно участие, отдел — один выполненный этап. Дата работы засчитывается человеку один раз, включая записи без кодов.</p>
        <table class="entries" aria-label="Участие сотрудников">
          <thead>
            <tr>
              <th scope="col">Сотрудник</th>
              <th v-for="column in columns" :key="column.id" scope="col">{{ column.title }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="person in rows" :key="person.id">
              <th scope="row">
                <button class="name" @click="selected = person">{{ person.name || person.username }}</button>
              </th>
              <td v-for="column in columns" :key="column.id" :class="column.id">{{ number(person[column.id]) }}</td>
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Итого по отделу</th>
              <td v-for="column in columns" :key="column.id" :class="column.id">{{ number(totals[column.id]) }}</td>
            </tr>
          </tfoot>
        </table>
      </details>
      <PersonDialog v-if="selected" :person="selected" :period="period" :initial-stage="stage" @close="selected = null" />
    </template>
  </section>
</template>
<script setup>
import { ref, computed, defineAsyncComponent } from 'vue'
import { comparePeople, number, share } from './insights'
import { stages } from './stages'

const PersonDialog = defineAsyncComponent(() => import('./PersonDialog.vue'))

const props = defineProps({ rows: Array, totals: Object, period: Object })
const selected = ref(null)
const stage = ref('')
const sort = ref('all')
const search = ref('')
const comparison = computed(() => comparePeople(props.rows, stage.value, sort.value, search.value))
const peak = computed(() => comparison.value[0]?.[sort.value] || 0)
const metricLabel = computed(() => ({
  all: 'Этапы по карточкам', rate: 'Личные этапы за день', solo: 'Личные этапы',
  team: 'Участия в команде', volume: 'Лично без кодов'
})[sort.value])
const columns = [
  { id: 'work_days', title: 'Дни' },
  { id: 'registered', title: 'Добавлено' },
  { id: 'samples', title: 'Образцы' },
  ...stages,
  { id: 'team', title: 'В команде' },
  { id: 'failed', title: 'Не удалось' },
  { id: 'removed', title: 'Снято' }
]
function initials(person) {
  return (person.name || person.username).trim().split(/\s+/).slice(0, 2).map(p => p[0]).join('').toUpperCase()
}
</script>
<style scoped>
@import './reports.css';
.staff { container-type: inline-size; }
.tools { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
select { background: white; border: 1px solid #bacbd4; border-radius: 8px; padding: 10px 12px; color: #102537; font: inherit; font-size: 14px; }
.tools input, select { font-weight: 400; min-width: 0; width: 100%; }
.comparison { margin: 20px 0 12px; font-variant-numeric: tabular-nums; }
.row, button.row {
  display: grid; grid-template-columns: minmax(0, 2.4fr) minmax(0, 2.3fr) .85fr 1fr 1fr 1fr; gap: 10px;
  padding: 11px 8px; align-items: center; text-align: center; width: 100%; box-sizing: border-box;
  border: none; border-radius: 0; border-bottom: 1px solid #e3eaef; overflow-wrap: anywhere;
}
.heading { font-size: 12px; color: #475569; font-weight: 600; background: #f5f8fa; }
.heading span:first-child, .heading span:nth-child(2) { text-align: left; }
button.row:hover:enabled { background: #f1f9f8; border-color: #e3eaef; }
.row div > small { display: none; }
.identity { display: flex; align-items: center; gap: 10px; text-align: left; }
.identity strong { color: #08695e; }
.identity div small { display: block; margin-top: 3px; font-size: 12px; }
.avatar { flex: 0 0 34px; line-height: 34px; text-align: center; color: #08695e; font-weight: 600; border-radius: 50%; background: #d7f0eb; font-size: 13px; }
.chart { display: flex; gap: 10px; align-items: center; text-align: right; }
.track { flex: 1; background: #e9f0f3; border-radius: 5px; height: 9px; }
.track i { display: block; background: #078375; height: 100%; border-radius: inherit; }
.chart b { min-width: 32px; }
.note { font-size: 13px; }
details { overflow-x: auto; }
summary { color: #08695e; font-size: 14px; font-weight: 600; cursor: pointer; }
.entries td, .entries th { font-size: 12px; padding: 11px 6px; }
.work_days { color: #08695e; font-weight: 600; }
button.name { text-align: left; padding: 0; border: 0; color: #08695e; font-weight: 600; font-size: 13px; overflow-wrap: anywhere; }
@container (max-width: 755px) {
  .heading { display: none; }
  .tools { grid-template-columns: 1fr 1fr; }
  .tools label:first-child { grid-column: 1 / -1; }
  .comparison { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(min(305px, 100%), 1fr)); }
  button.row { grid-template-columns: 1fr 1fr; border: 1px solid #d5e0e5; border-radius: 10px; padding: 12px; }
  .row div > small { display: block; font-size: 12px; text-align: left; }
  .identity, .chart { grid-column: 1 / -1; }
  .chart small { max-width: 44%; }
  .row div:nth-child(n+3) { display: flex; justify-content: space-between; gap: 6px; align-items: center; font-weight: 600; }
  .row div:nth-child(n+3) small { font-weight: 400; }
}
@container (max-width: 495px) { .tools { grid-template-columns: minmax(0, 1fr); } }
</style>
