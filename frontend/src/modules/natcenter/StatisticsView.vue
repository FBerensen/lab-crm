<template>
  <section :aria-busy="loading">
    <header>
      <h2>Статистика Наццентра</h2>
      <small v-if="data">Часовой пояс · {{ data.timezone }}</small>
    </header>
    <div class="bar"><ReportPeriod :loading="loading" @change="load" /></div>
    <p v-if="loading" role="status">Загружаем сводку…</p>
    <template v-if="data && totals">
      <div class="cards">
        <div><span>Новые образцы</span><strong>{{ data.totals.registered }}</strong></div>
        <div><span>Образцы с выполненными этапами</span><strong>{{ data.totals.samples }}</strong></div>
        <div><span>Этапы по карточкам</span><strong>{{ data.totals.done }}</strong></div>
        <div><span>Из них в команде</span><strong>{{ data.totals.team }}</strong></div>
        <div><span>Человеко-дни</span><strong>{{ data.totals.work_days }}</strong></div>
      </div>
      <section class="card">
        <h3>Общий объём без кодов образцов</h3>
        <p>Одна запись учитывается один раз на всю группу. Эти количества показаны отдельно от отметок в карточках.</p>
        <TeamTable :teams="totals.teams" label="Объём по составу группы" />
        <p v-if="totals.teams.length" class="total">Всего по записям без кодов — {{ totals.totals.done }}</p>
      </section>
      <section class="card">
        <h3>Командные этапы по карточкам</h3>
        <p>Учитывается состав исполнителей. Сотрудник, который только внёс запись, в список исполнителей не входит.</p>
        <TeamTable :teams="data.teams" label="Командные этапы" />
      </section>
      <section class="card staff">
        <h3>Участие сотрудников</h3>
        <p>В столбце «Дни» каждая дата работы засчитывается сотруднику один раз, даже если его указали в нескольких командах и он сам добавил отметку. Учитываются выполненные этапы и действующие общие записи. В итоге отдела показана сумма дней всех исполнителей.</p>
        <table v-if="data.rows.length" class="entries" aria-label="Участие сотрудников">
          <thead>
            <tr>
              <th scope="col">Сотрудник</th>
              <th v-for="column in columns" :key="column.id" scope="col">{{ column.title }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="person in data.rows" :key="person.id">
              <th scope="row">
                <strong>{{ person.name || person.username }}</strong>
                <small v-if="person.name">{{ person.username }}</small>
              </th>
              <td v-for="column in columns" :key="column.id" :class="column.id">
                <span class="phone-label" aria-hidden="true">{{ column.title }}</span>
                {{ metric(person, column.id) }}
              </td>
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Итого по отделу</th>
              <td v-for="column in columns" :key="column.id" :class="column.id">
                <span class="phone-label" aria-hidden="true">{{ column.title }}</span>
                {{ metric(data.totals, column.id) }}
              </td>
            </tr>
          </tfoot>
        </table>
        <p v-else>За выбранный период записей нет.</p>
        <small>Числа по этапам относятся к карточкам образцов. Этап учитывается по дате работы у каждого исполнителя, а в итоге отдела — один раз. Объёмы из общих записей показаны отдельно.</small>
      </section>
    </template>
  </section>
</template>
<script setup>
import { onMounted, ref } from 'vue'
import { fetchApi } from '../../services/api'
import { stages } from './stages'
import ReportPeriod from './ReportPeriod.vue'
import TeamTable from './TeamTable.vue'

const columns = [
  { id: 'work_days', title: 'Дни' },
  { id: 'registered', title: 'Добавлено' },
  ...stages,
  { id: 'solo', title: 'Лично' },
  { id: 'team', title: 'В команде' },
  { id: 'failed', title: 'Не удалось' },
  { id: 'removed', title: 'Снято' }
]

function metric(counts, key) {
  return key === 'solo' ? counts.done - counts.team : counts[key]
}

const loading = ref(false)
const data = ref(null)
const totals = ref(null)

async function load(period = {}) {
  loading.value = true
  const query = new URLSearchParams(period)
  try {
    const [stats, work] = await Promise.all([
      fetchApi('/api/natcenter/stats/?' + query),
      fetchApi('/api/natcenter/summary-work/?' + query)
    ])
    data.value = stats
    totals.value = work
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
.cards div { display: flex; flex-direction: column; justify-content: space-between; }
.total, .work_days { color: #08695e; font-weight: 600; }
.total { margin: 16px 0 0; }
.staff { container-type: inline-size; }
.entries { margin-bottom: 12px; }
.entries th, .entries td { padding: 12px 7px; }
.entries th { font-size: 12px; }
.entries th[scope="row"] { font-size: 13px; overflow-wrap: anywhere; color: inherit; background: inherit; }
.entries th small { display: block; font-weight: 400; margin-top: 3px; }
.phone-label { display: none; }
@media (max-width: 600px) {
  .cards div:last-child { grid-column: 1 / -1; flex-direction: row; align-items: center; }
  .cards div:last-child strong { margin-top: 0; }
}
@container (max-width: 930px) {
  .entries, .entries tfoot { display: block; }
  .entries thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .entries tbody { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(340px, 100%), 1fr)); gap: 12px; }
  .entries tr {
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 12px;
    padding: 10px; border: 1px solid #d5e0e5; border-radius: 10px;
  }
  .entries th[scope="row"] { padding: 0 0 7px; grid-column: 1 / -1; min-width: 0; }
  .entries th small { display: inline; margin-left: 6px; font-size: 12px; }
  .entries td {
    display: flex; justify-content: space-between; align-items: baseline; gap: 4px; padding: 0; border: 0;
    font-weight: 600; text-align: left;
  }
  .phone-label { display: inline; font-size: 12px; color: #475569; font-weight: 400; hyphens: auto; }
  .work_days .phone-label { color: inherit; font-weight: 600; }
  .entries tfoot { margin-top: 12px; border-radius: 10px; }
}
</style>
