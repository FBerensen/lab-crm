<template>
  <section class="equipment">
    <header class="heading">
      <div>
        <h1>Запись на приборы</h1>
        <div v-if="data" class="subtitle"><UiIcon name="clock" /> Время лаборатории · {{ data.time_zone }}</div>
      </div>
      <button class="primary" type="button" :disabled="!available.length || loading || (instrument !== '' && !selectedAvailable)" @click="openForm()">
        <span aria-hidden="true">＋</span> Новая запись
      </button>
    </header>

    <nav v-if="data" aria-label="Разделы приборов" class="sections-nav">
      <button v-for="group in data.sections" :key="group.id" type="button" :aria-pressed="section === group.id"
              @click="chooseSection(group.id)">
        <UiIcon :name="icons[group.id]" /> {{ group.name }}
        <span :title="'Приборов в разделе · ' + count(group.id)">{{ count(group.id) }}</span>
      </button>
    </nav>

    <section class="card schedule" aria-labelledby="schedule-title" :aria-busy="loading">
      <div class="schedule-head">
        <h2 id="schedule-title">Кто записался</h2>
        <div class="schedule-actions">
          <label class="show-status">
            <input v-model="showStatus" type="checkbox" />
            Показывать статус
          </label>
          <button type="button" class="link" :disabled="loading" @click="load(data?.page || 1)">
            <UiIcon name="timeline" /> Обновить
          </button>
        </div>
      </div>
      <div v-if="data" class="filters">
        <div class="days" role="group" aria-label="Период расписания">
          <button v-for="[value, label] in periods" :key="value" type="button"
                  :aria-pressed="day === value" @click="chooseDay(value)">{{ label }}</button>
        </div>
        <input aria-label="Дата расписания" title="Выбрать дату" type="date" :value="data.day || ''"
               :class="{ chosen: customDay }" @change="chooseDay($event.target.value)" />
        <select aria-label="Расписание прибора" :value="instrument" @change="chooseInstrument($event.target.value)">
          <option value="">Все приборы раздела</option>
          <option v-for="item in instruments" :key="item.id" :value="item.id">{{ instrumentTitle(item) }}</option>
        </select>
      </div>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <p v-if="error" class="message error" role="alert">{{ error }}</p>
      <p v-else-if="loading && !refreshing" class="message" role="status">Загружаем расписание…</p>
      <template v-else-if="data">
        <div v-if="!rows.length" class="empty">
          <UiIcon name="equipment" />
          <strong v-if="!instruments.length">В разделе пока нет приборов</strong>
          <strong v-else>{{ day ? 'На этот день записей нет' : 'Текущих и предстоящих записей нет' }}</strong>
          <span v-if="instrument">Выбран прибор «{{ byId.get(Number(instrument))?.name }}»</span>
          <button v-if="instrument || day" class="link" type="button" @click="day = ''; chooseSection(section)">Сбросить фильтры</button>
        </div>
        <table v-else aria-label="Записи сотрудников" class="agenda" :class="{ compact: !showStatus }">
          <thead>
            <tr>
              <th>Дата и время</th><th>Прибор</th><th>Сотрудник</th><th>Цель записи</th>
              <th v-if="showStatus" class="status-heading">Статус</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id" :class="{ current: showStatus && row.state === 'active' }">
              <td class="slot">
                <strong>{{ row.times }}</strong>
                <small>{{ row.dates }}</small>
              </td>
              <td class="device">
                <button class="device-name" type="button" :title="'Все записи прибора ' + row.instrument"
                        @click="chooseInstrument(String(row.instrument_id))">{{ row.instrument }}</button>
                <small>{{ row.device.room }}<template v-if="row.device.code !== row.instrument"> · {{ row.device.code }}</template></small>
              </td>
              <td class="person">
                <div class="who">
                  <span class="avatar" aria-hidden="true">{{ initials(row.name) }}</span>
                  <div><strong>{{ row.name }}</strong><small v-if="row.mine" class="you">Ваша запись</small></div>
                </div>
              </td>
              <td class="purpose">{{ row.purpose }}</td>
              <td v-if="showStatus" class="status"><span class="badge" :class="row.state">{{ states[row.state] }}</span></td>
            </tr>
          </tbody>
        </table>
        <footer>
          <span role="status">Записей · {{ data.total }}</span>
          <template v-if="data.pages > 1">
            <button type="button" class="link" :disabled="loading || data.page === 1" @click="load(data.page - 1)">Назад</button>
            <span>{{ data.page }} из {{ data.pages }}</span>
            <button type="button" class="link" :disabled="loading || data.page === data.pages" @click="load(data.page + 1)">Далее</button>
          </template>
          <small v-else>Обновлено в {{ clock(data.now) }}</small>
        </footer>
      </template>
    </section>

    <section v-if="instruments.length" class="card devices" aria-labelledby="devices-title">
      <h2 id="devices-title">Приборы раздела <span>{{ instruments.length }}</span></h2>
      <article v-for="item in instruments" :key="item.id" :class="{ selected: item.id === Number(instrument) }">
        <div>
          <button type="button" class="device-name" :title="'Посмотреть расписание · ' + item.name"
                  @click="showSchedule(item.id)">{{ item.name }}</button>
          <small><template v-if="item.code !== item.name">{{ item.code }} · </template>{{ item.room }}</small>
        </div>
        <div class="info">{{ item.kind }}<small v-if="item.gradient_axis !== 'none'">{{ item.gradient_label }}</small></div>
        <span v-if="item.status !== 'active'" class="unavailable">{{ item.status_label }}</span>
        <div class="actions">
          <button type="button" class="link" @click="showSchedule(item.id)">Расписание</button>
          <button v-if="item.status === 'active'" type="button" class="outline" @click="openForm(item.id)">Записаться</button>
        </div>
      </article>
    </section>
    <BookingDialog v-if="draft" :instruments="available" :initial="draft" :time-zone="data.time_zone"
                   @close="draft = null" @created="created" @refresh="load(1, true)" />
  </section>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import UiIcon from '../../components/UiIcon.vue'
import { fetchApi, session } from '../../services/api'
import BookingDialog from './BookingDialog.vue'
import { clock, dateText, dayOf, initials, instrumentTitle, period, scheduleUrl, state } from './schedule.js'

const icons = { pcr: 'assays', gels: 'electrophoresis', extraction: 'dna_extraction', other: 'equipment' }
const periods = [['', 'Ближайшие'], ['today', 'Сегодня'], ['tomorrow', 'Завтра']]
const states = { active: 'Идёт сейчас', planned: 'Предстоит', ended: 'Завершена' }
const statusKey = 'labcrm.equipment.showStatus.' + session.value.username
const showStatus = ref(false)
try {
  showStatus.value = localStorage.getItem(statusKey) === 'true'
} catch { /* Хранилище браузера может быть отключено. */ }
watch(showStatus, enabled => {
  try { localStorage.setItem(statusKey, String(enabled)) } catch { /* Выбор действует до закрытия страницы. */ }
})
const section = ref('pcr')
const instrument = ref('')
const day = ref('')
const data = shallowRef(null)
const draft = ref(null)
const error = ref('')
const notice = ref('')
const loading = ref(false)
const refreshing = ref(false)
const customDay = computed(() => !periods.some(([key]) => day.value === key))
const devices = computed(() => data.value?.instruments || [])
const byId = computed(() => new Map(devices.value.map(i => [i.id, i])))
const instruments = computed(() => devices.value.filter(i => i.section === section.value))
const available = computed(() => instruments.value.filter(i => i.status === 'active'))
const selectedAvailable = computed(() => available.value.find(i => i.id === Number(instrument.value)))
const rows = computed(() => (data.value?.bookings || []).map(row => ({
  ...row, ...period(row), device: byId.value.get(row.instrument_id), state: state(row, data.value.now),
})))
const count = id => devices.value.filter(i => i.section === id).length

let version = 0
async function load(page = 1, background = false) {
  const request = ++version
  loading.value = true
  refreshing.value = background
  error.value = ''
  try {
    const next = await fetchApi(scheduleUrl({ section: section.value, instrument: instrument.value, day: day.value, page }), { silent: true })
    if (request === version) data.value = next
  } catch (e) {
    if (request === version) error.value = e.message
  } finally {
    if (request === version) loading.value = refreshing.value = false
  }
}

function chooseSection(id) {
  section.value = id
  instrument.value = ''
  notice.value = ''
  load()
}

function chooseDay(value) {
  day.value = value
  notice.value = ''
  load()
}

function chooseInstrument(value) {
  instrument.value = value
  notice.value = ''
  load()
}

function showSchedule(id) {
  chooseInstrument(String(id))
  document.getElementById('schedule-title')?.scrollIntoView({ block: 'start' })
}

function openForm(id) {
  draft.value = {
    instrument_id: id || selectedAvailable.value?.id || available.value[0].id,
    day: data.value.day || data.value.today,
    now: data.value.now,
  }
}

function created(booking) {
  draft.value = null
  day.value = dayOf(booking.start_time)
  instrument.value = String(booking.instrument_id)
  notice.value = 'Запись создана · ' + dateText(day.value) + ' · ' + period(booking).times
  load()
  document.getElementById('schedule-title')?.scrollIntoView({ block: 'nearest' })
}

let timer
function refreshVisible() {
  if (!document.hidden && !loading.value && !draft.value) load(data.value?.page || 1, true)
}
onMounted(() => {
  load()
  timer = setInterval(refreshVisible, 60000)
  document.addEventListener('visibilitychange', refreshVisible)
})
onUnmounted(() => {
  version++
  clearInterval(timer)
  document.removeEventListener('visibilitychange', refreshVisible)
})
</script>

<style scoped src="./equipment.css"></style>
