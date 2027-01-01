<template>
  <div class="key">
    <span><i class="swatch own"></i>Мои записи</span>
    <span><i class="swatch"></i>Записи коллег</span>
    <span v-if="resources.some(item => item.locked)"><i class="swatch locked"></i>Запись закрыта</span>
    <span class="hint">Нажмите на ячейку, чтобы выбрать время и длительность.</span>
  </div>
  <div class="viewport" tabindex="0" role="region" aria-label="Расписание на семь дней">
    <table aria-label="Расписание на неделю">
      <colgroup><col class="resource" /><col v-for="day in days" :key="day.date" /></colgroup>
      <thead>
        <tr>
          <th scope="col">{{ extraction ? 'Вид работы' : 'Прибор' }}</th>
          <th v-for="day in days" :key="day.date" scope="col" :class="day.style" :aria-current="day.style.today ? 'date' : undefined">
            <span>{{ day.weekday }}</span>
            <time :datetime="day.date">{{ day.label }}</time>
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in grid" :key="row.item.id" :class="{ locked: row.item.locked }">
          <th scope="row">
            <strong>{{ row.item.name }}</strong>
            <small v-if="row.item.room && row.item.room !== '—'">{{ row.item.room }}</small>
            <small v-if="row.item.locked" class="reason">{{ row.item.locked }}</small>
          </th>
          <td v-for="cell in row.cells" :key="cell.date" :class="cell.style">
            <button type="button" class="cell" :disabled="!!row.item.locked"
                    :aria-label="cell.title" :title="cell.title" :data-day="cell.date"
                    @click="emit('book', row.item.id, cell.date, cell.entries)">
              <span v-for="b in cell.entries.slice(0, 2)" :key="b.id" class="slot" :class="{ own: b.mine }">
                <b>{{ b.from }}–{{ b.to }}</b>
                <span>{{ b.name }}</span>
                <span v-if="showStatus">{{ states[b.state] }}</span>
              </span>
              <span v-if="cell.entries.length > 2" class="more">Ещё {{ cell.entries.length - 2 }}</span>
              <span v-if="!cell.entries.length" class="add" aria-hidden="true">{{ row.item.locked ? '—' : '+' }}</span>
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { dateText, dayEntries, daysInView, states } from './schedule.js'

const props = defineProps({
  first: String, today: String, resources: Array, rows: Array, extraction: Boolean, showStatus: Boolean,
})
const emit = defineEmits(['book'])
const weekday = new Intl.DateTimeFormat('ru-RU', { weekday: 'short', timeZone: 'UTC' })
const days = computed(() => daysInView(props.first, 7).map(date => {
  const d = new Date(date + 'T00:00Z')
  const today = date === props.today
  return {
    date, weekday: today ? 'Сегодня' : weekday.format(d), label: dateText(date).slice(0, 5),
    style: { today, weekend: [0, 6].includes(d.getUTCDay()) },
  }
}))

const grid = computed(() => {
  const groups = new Map()
  for (const row of props.rows) {
    const id = row.activity || row.instrument_id
    if (!groups.has(id)) groups.set(id, [])
    groups.get(id).push(row)
  }
  return props.resources.map(item => {
    const bookings = groups.get(item.id) || []
    const cells = days.value.map(day => {
      const entries = dayEntries(bookings, day.date)
      const title = [
        item.name, dateText(day.date),
        ...entries.map(b => b.from + '–' + b.to + ' · ' + b.name + ' · ' + b.purpose),
        item.locked || 'Выбрать время',
      ].join('\n')
      return { ...day, entries, title }
    })
    return { item, cells }
  })
})
</script>

<style scoped>
.key { display:flex; flex-wrap:wrap; gap:8px 18px; padding:0 20px 14px; font-size:13px; color:#486174; }
.key span { display:inline-flex; align-items:center; gap:6px; }
.swatch { width:10px; height:10px; border-radius:3px; background:#5994d2; }
.swatch.own { background:#11967e; }
.swatch.locked { background:#a1acb4; }
.hint { margin-left:auto; }
.viewport { overflow:auto; max-height:72vh; border-block:1px solid #dce6ee; scrollbar-color:#a6bbc9 #f2f6f9; }
table { border-collapse:separate; border-spacing:0; table-layout:fixed; min-width:960px; font-variant-numeric:tabular-nums; }
.resource { width:190px; }
th, td { padding:0; text-align:center; border:solid #dfe8ef; border-width:0 1px 1px 0; }
th:last-child, td:last-child { border-right:0; }
tbody tr:last-child > * { border-bottom:0; }
thead th { position:sticky; top:0; z-index:2; height:58px; background:#f3f7fa; font-size:13px; }
thead span { display:block; text-transform:capitalize; font-size:12px; font-weight:550; }
time { display:block; font-size:16px; font-weight:700; color:#17394e; margin-top:2px; }
thead .weekend { background:#ebeff5; }
thead .today { background:#d9f3ed; color:#096659; box-shadow:inset 0 3px #149480; }
.today time { color:#045d52; }
th:first-child { position:sticky; left:0; z-index:1; text-align:left; padding:10px 15px; box-sizing:border-box; }
thead th:first-child { z-index:3; }
tbody th { color:#18394c; background:white; overflow-wrap:anywhere; }
tbody small { display:block; font-size:12px; margin-top:4px; color:#526a7c; font-weight:450; }
td { height:76px; }
td.weekend { background:#f7f9fc; }
td.today { background:#f3fbf9; }
.cell { display:flex; flex-direction:column; justify-content:center; gap:4px; padding:5px; box-sizing:border-box; cursor:pointer; font:inherit; width:100%; min-height:100%; background:transparent; color:#536b7d; border:none; }
.cell:enabled:hover, .cell:focus-visible { background:#e1f5f0; box-shadow:inset 0 0 0 2px #249a89; outline:none; }
.add { font-size:21px; font-weight:400; color:#839da9; }
.cell:hover .add, .cell:focus-visible .add { color:#07695e; }
.slot { display:grid; border-left:3px solid #508bca; padding:6px; border-radius:6px; background:#e8f1fe; color:#234f7b; gap:2px; font-size:12px; text-align:left; line-height:1.28; overflow-wrap:anywhere; }
.slot b { white-space:nowrap; font-size:13px; }
.slot.own { background:#ddf6ee; border-color:#129178; color:#075d4e; }
.more { font-size:12px; color:#135c61; }
.locked td { background:repeating-linear-gradient(135deg,#f9fafb,#f9fafb 5px,#f2f5f7 5px,#f2f5f7 10px); }
.locked th { background:#f7f8fa; }
.reason { color:#92451d; }
.cell:disabled { cursor:not-allowed; }
@media (max-width:740px) {
  .key { padding-inline:14px; }
  .hint { margin-left:0; }
  .resource { width:124px; }
  th:first-child { padding:8px; font-size:13px; }
  table { min-width:894px; }
}
</style>
