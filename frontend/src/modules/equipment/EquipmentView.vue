<template>
  <section class="equipment">
    <header class="heading">
      <div>
        <h1>Запись на приборы</h1>
        <div v-if="data" class="subtitle"><UiIcon name="clock" /> Время лаборатории · {{ data.time_zone }}</div>
      </div>
      <button class="primary" type="button" :disabled="loading || (!extraction && (!available.length || (instrument !== '' && !selectedAvailable)))" @click="openForm()">
        <span aria-hidden="true">＋</span> Новая запись
      </button>
    </header>

    <nav v-if="data" aria-label="Разделы приборов" class="sections-nav">
      <button v-for="group in data.sections" :key="group.id" type="button" :aria-pressed="section === group.id"
              @click="chooseSection(group.id)">
        <UiIcon :name="icons[group.id]" /> {{ group.name }}
        <span :title="(group.id === 'extraction' ? 'Видов работ · ' : 'Приборов · ') + count(group.id)">{{ count(group.id) }}</span>
      </button>
    </nav>

    <button v-if="section !== 'other' && session?.service_due" class="due" type="button" @click="chooseSection('other')">
      <UiIcon name="clock" /> Требуется отметка о регламентных работах · {{ session.service_due }} <b>Перейти →</b>
    </button>
    <ServiceLog v-if="section === 'other' && data?.service" :service="data.service" :today="data.today"
                @updated="servicePage = 1; load(data.page, true)" @page="servicePage = $event; load(data.page, true)" />

    <section class="card schedule" aria-labelledby="schedule-title" :aria-busy="loading">
      <div class="schedule-head">
        <div class="view-picker">
          <h2 id="schedule-title">Расписание</h2>
          <div class="days" role="group" aria-label="Вид расписания">
            <button type="button" :aria-pressed="weekly" @click="setView(true)">Неделя</button>
            <button type="button" :aria-pressed="!weekly" @click="setView(false)">Список</button>
          </div>
        </div>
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
        <div v-if="weekly" class="week-nav" role="group" aria-label="Период расписания">
          <button type="button" class="arrow" aria-label="На неделю назад" :disabled="loading" @click="moveWeek(-7)">‹</button>
          <button type="button" :disabled="loading" @click="chooseDay('today')">Сегодня</button>
          <button type="button" class="arrow" aria-label="На неделю вперёд" :disabled="loading" @click="moveWeek(7)">›</button>
        </div>
        <div v-else class="days" role="group" aria-label="Период расписания">
          <button v-for="[value, label] in periods" :key="value" type="button"
                  :aria-pressed="day === value" @click="chooseDay(value)">{{ label }}</button>
        </div>
        <input aria-label="Дата расписания" :title="weekly ? 'Первый день недели' : 'Выбрать дату'" type="date" :value="data.day || ''"
               :class="{ chosen: customDay }" @change="chooseDay($event.target.value)" />
        <select v-if="extraction" aria-label="Расписание по виду работы" :value="activity" @change="chooseActivity($event.target.value)">
          <option value="">Все виды работ</option>
          <option v-for="item in data.activities" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
        <select v-else aria-label="Расписание прибора" :value="instrument" @change="chooseInstrument($event.target.value)">
          <option value="">Все приборы раздела</option>
          <option v-for="item in instruments" :key="item.id" :value="item.id">{{ instrumentTitle(item) }}</option>
        </select>
      </div>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <p v-if="error" class="message error" role="alert">{{ error }}</p>
      <p v-else-if="loading && !refreshing" class="message" role="status">Загружаем расписание…</p>
      <template v-else-if="data">
        <WeekGrid v-if="weekly && resources.length" :key="data.day + section" :first="data.day" :today="data.today"
                  :resources="resources" :rows="rows" :extraction="extraction" :show-status="showStatus"
                  @book="bookCell" />
        <div v-else-if="!rows.length" class="empty">
          <UiIcon name="equipment" />
          <strong v-if="!extraction && !instruments.length">В разделе пока нет приборов</strong>
          <strong v-else>{{ day ? 'На этот день записей нет' : 'Текущих и предстоящих записей нет' }}</strong>
          <span v-if="instrument">Выбран прибор «{{ byId.get(Number(instrument))?.name }}»</span>
          <button v-if="instrument || day || activity" class="link" type="button" @click="day = weekly ? 'today' : ''; chooseSection(section)">Сбросить фильтры</button>
        </div>
        <table v-else aria-label="Записи сотрудников" class="agenda" :class="{ compact: !showStatus }">
          <thead>
            <tr>
              <th>Дата и время</th><th>{{ extraction ? 'Вид работы' : 'Прибор' }}</th><th>Сотрудник</th><th>{{ extraction ? 'Примечание' : 'Цель записи' }}</th>
              <th v-if="showStatus" class="status-heading">Статус</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id" :class="{ current: showStatus && row.state === 'active' }">
              <td class="slot">
                <strong>{{ row.times }}</strong>
                <small>{{ row.dates }}</small>
              </td>
              <td v-if="row.activity" class="device">
                <button class="device-name" type="button" @click="chooseActivity(row.activity)">{{ row.activity_name }}</button>
                <details v-if="row.checklist.length" class="supplies">
                  <summary>Отмечено · {{ row.checklist.length }}</summary>
                  <small v-for="item in data.supplies.filter(item => row.checklist.includes(item.id))" :key="item.id">✓ {{ item.name }}</small>
                </details>
              </td>
              <td v-else-if="extraction" class="device">{{ row.instrument }}<small>Запись на прибор</small></td>
              <td v-else class="device">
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
              <td class="purpose">{{ row.activity_name === row.purpose ? '—' : row.purpose }}</td>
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

    <section v-if="extraction && data" class="card devices">
      <h2>Виды работ</h2>
      <p class="subtitle">Запись по желанию. Несколько сотрудников могут отметить одно время.</p>
      <article v-for="item in data.activities" :key="item.id" :class="{ selected: item.id === activity }">
        <button type="button" class="device-name" @click="chooseActivity(item.id)">{{ item.name }}</button>
        <div class="actions">
          <button type="button" class="link" @click="chooseActivity(item.id)">Расписание</button>
          <button type="button" class="outline" @click="openForm(item.id)">Записаться</button>
        </div>
      </article>
      <details v-if="instruments.length" class="archive">
        <summary>Оборудование раздела · {{ instruments.length }}</summary>
        <small v-for="item in instruments" :key="item.id">{{ instrumentTitle(item) }} · {{ item.room }} · {{ item.status_label }}</small>
      </details>
    </section>
    <section v-else-if="instruments.length" class="card devices" aria-labelledby="devices-title">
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
                   :activities="data.activities" :supplies="data.supplies"
                   @close="draft = null" @created="created" @refresh="load(1, true)" />
  </section>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import UiIcon from '../../components/UiIcon.vue'
import { fetchApi, session } from '../../services/api'
import BookingDialog from './BookingDialog.vue'
import ServiceLog from './ServiceLog.vue'
import WeekGrid from './WeekGrid.vue'
import { clock, dateText, dayOf, initials, instrumentTitle, nextStart, period, readRange, scheduleUrl, shiftDay, state, states } from './schedule.js'

const icons = { pcr: 'assays', gels: 'electrophoresis', extraction: 'dna_extraction', other: 'equipment' }
const periods = [['', 'Ближайшие'], ['today', 'Сегодня'], ['tomorrow', 'Завтра']]
const statusKey = 'labcrm.equipment.showStatus.' + session.value.username
const showStatus = ref(false)
try {
  showStatus.value = localStorage.getItem(statusKey) === 'true'
} catch { /* Хранилище браузера может быть отключено. */ }
watch(showStatus, enabled => {
  try { localStorage.setItem(statusKey, String(enabled)) } catch { /* Выбор действует до закрытия страницы. */ }
})
const route = useRoute()
const router = useRouter()
const section = ref(Object.hasOwn(icons, route.query.section) ? route.query.section : 'pcr')
const extraction = computed(() => section.value === 'extraction')
const activity = ref('')
const servicePage = ref(1)
const instrument = ref('')
const weekly = ref(true)
const day = ref('today')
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
const count = id => id === 'extraction' ? data.value.activities.length : devices.value.filter(i => i.section === id).length
const resources = computed(() => {
  if (extraction.value) {
    const jobs = data.value.activities.filter(item => !activity.value || item.id === activity.value)
    const legacy = new Set(rows.value.map(row => row.instrument_id).filter(Boolean))
    return jobs.concat(instruments.value.filter(item => legacy.has(item.id))
      .map(item => ({ ...item, locked: 'Архив прибора' })))
  }
  return instruments.value.filter(item => !instrument.value || item.id === Number(instrument.value))
    .map(item => ({ ...item, locked: item.status === 'active' ? '' : item.status_label }))
})

let version = 0
async function load(page = 1, background = false) {
  const request = ++version
  loading.value = true
  refreshing.value = background
  error.value = ''
  try {
    const filters = {
      section: section.value, instrument: instrument.value, day: day.value, activity: activity.value, page,
      servicePage: servicePage.value,
    }
    const next = weekly.value
      ? await readRange(fetchApi, { ...filters, days: 7 })
      : await fetchApi(scheduleUrl(filters), { silent: true })
    if (request !== version) return
    data.value = next
    if (next.service && session.value) {
      const due = next.service.cards.filter(i => i.due).length
      if (session.value.service_due !== due) session.value = { ...session.value, service_due: due }
    }
  } catch (e) {
    if (request === version) error.value = e.message
  } finally {
    if (request === version) loading.value = refreshing.value = false
  }
}

function chooseSection(id) {
  section.value = id
  servicePage.value = 1
  activity.value = ''
  instrument.value = ''
  notice.value = ''
  load()
}

function chooseDay(value) {
  day.value = value || (weekly.value ? 'today' : '')
  notice.value = ''
  load()
}

function moveWeek(delta) {
  const date = shiftDay(data.value.day, delta)
  if (date) chooseDay(date)
}

function setView(value) {
  if (weekly.value === value) return
  weekly.value = value
  chooseDay(value ? day.value : day.value === 'today' ? '' : day.value)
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

function chooseActivity(value) {
  activity.value = value
  notice.value = ''
  load()
  document.getElementById('schedule-title')?.scrollIntoView({ block: 'nearest' })
}

function bookCell(id, date, entries) {
  openForm(id, '', date, nextStart(date, data.value.now, entries))
}

function openForm(id, purpose = '', date, start) {
  draft.value = {
    ...(extraction.value
      ? { activity: id || activity.value || data.value.activities[0].id }
      : { instrument_id: id || selectedAvailable.value?.id || available.value[0].id }),
    purpose,
    day: date || data.value.day || data.value.today,
    start,
    now: data.value.now,
  }
}

function created(booking) {
  draft.value = null
  const date = dayOf(booking.start_time)
  if (!weekly.value || date < data.value.day || date > shiftDay(data.value.day, 6)) day.value = date
  if (!weekly.value || instrument.value) instrument.value = booking.instrument_id ? String(booking.instrument_id) : ''
  if (!weekly.value || activity.value) activity.value = booking.activity || ''
  const slot = period(booking)
  notice.value = 'Запись создана · ' + slot.dates + ' · ' + slot.times
  load(1, weekly.value)
  document.getElementById('schedule-title')?.scrollIntoView({ block: 'nearest' })
}

let timer
function refreshVisible() {
  if (!document.hidden && !loading.value && !draft.value) load(data.value?.page || 1, true)
}
onMounted(() => {
  load().then(() => {
    if (!data.value || route.query.book !== '1') return
    const { purpose, book, ...rest } = route.query
    if (extraction.value || available.value.length) {
      openForm(null, typeof purpose === 'string' ? purpose.slice(0, 240) : '')
    }
    router.replace({ query: rest })
  })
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
