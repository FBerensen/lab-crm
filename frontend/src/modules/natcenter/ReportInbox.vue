<template>
  <button class="notifications" aria-haspopup="dialog" @click="open">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true">
      <path d="M5 10a7 7 0 1 1 14 0c0 3 2 5 2 7H3c0-2 2-4 2-7ZM9.5 20q2.5 3 5 0"/>
    </svg>
    Отчёты Наццентра
    <b v-if="unread" aria-live="polite">{{ unread }}</b>
  </button>
  <Teleport to="body">
    <StatsDialog v-if="visible" title="Ежемесячные отчёты" subtitle="Наццентр · Уведомления" @close="visible = false">
      <p v-if="error" role="alert">{{ error }} <button @click="load(data?.page || 1)">Обновить</button></p>
      <p v-if="busy" role="status">Загружаем отчёты…</p>
      <template v-if="data">
        <p v-if="!data.subscribed">Вы видите архив. Письма и личные уведомления получают сотрудники группы «Руководители».</p>
        <template v-else>
          <p v-if="!data.email_configured" class="notice">Почтовый сервер не настроен. Отчёты доступны в CRM.</p>
          <p v-if="!data.has_address" class="notice">Для получения писем укажите действующий адрес в профиле.</p>
        </template>
        <p v-if="!data.total">Пока нет отчётов. Сводка за предыдущий месяц появится при запуске планировщика.</p>
        <article v-for="item in data.rows" :key="item.id">
          <button :aria-expanded="selected === item.id" :disabled="saving || busy" @click="toggle(item)">
            <span>
              <strong>{{ monthName(item.month) }}</strong>
              <small>Сформирован {{ formatTime(item.created_at) }}</small>
              <small v-if="item.sent">Письмо отправлено</small>
              <small v-else-if="item.failed" class="notice">Не удалось отправить письмо. Повторим автоматически.</small>
              <small v-else-if="item.personal && data.email_configured && data.has_address">Письмо в очереди</small>
            </span>
            <b v-if="!item.read">Новое</b>
            <span aria-hidden="true">{{ selected === item.id ? '−' : '+' }}</span>
          </button>
          <div v-if="selected === item.id" class="report">
            <section v-for="(section, i) of item.body.split('\n\n')" :key="i">
              <strong>{{ section.split('\n')[0] }}</strong>
              <p>{{ section.split('\n').slice(1).join('\n') }}</p>
            </section>
          </div>
        </article>
        <StatsPager :result="data" :busy="busy || saving" @change="load" />
      </template>
    </StatsDialog>
  </Teleport>
</template>
<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { fetchApi, postApi, session } from '../../services/api'
import { formatTime } from './stages'
import StatsDialog from './StatsDialog.vue'
import StatsPager from './StatsPager.vue'

const emit = defineEmits(['unread'])
const url = '/api/natcenter/notifications/'
const visible = ref(false)
const data = ref(null)
const error = ref('')
const busy = ref(false)
const saving = ref(false)
const unread = ref(session.value?.reports_unread ?? 0)
const selected = ref(null)
let timer
let revision = 0
const interval = 5 * 60 * 1000
let checked = Date.now()

function monthName(month) {
  const name = new Intl.DateTimeFormat('ru-RU', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(month))
  return name[0].toUpperCase() + name.slice(1)
}
function update(count) {
  checked = Date.now()
  unread.value = count
  emit('unread', count)
}
async function refresh() {
  if (document.hidden || visible.value || saving.value || Date.now() - checked < interval) return
  checked = Date.now()
  const token = ++revision
  try {
    const result = await fetchApi(url + '?count=1', { silent: true })
    if (token === revision) update(result.unread)
  } catch {
    // Фоновая проверка не должна закрывать форму, в которой работает сотрудник.
  }
}
function open() {
  visible.value = true
  load(1)
}
async function load(page) {
  const token = ++revision
  busy.value = true
  error.value = ''
  selected.value = null
  data.value = null
  try {
    const result = await fetchApi(url + '?page=' + page, { silent: true })
    if (token !== revision) return
    data.value = result
    update(result.unread)
  } catch (e) {
    if (token === revision) error.value = e.message
  } finally {
    if (token === revision) busy.value = false
  }
}
async function toggle(item) {
  selected.value = selected.value === item.id ? null : item.id
  if (item.read || !selected.value) return
  saving.value = true
  error.value = ''
  try {
    const result = await postApi(url, { read: item.id })
    item.read = true
    update(result.unread)
  } catch (e) {
    error.value = e.message
  } finally {
    saving.value = false
  }
}
onMounted(() => {
  emit('unread', unread.value)
  timer = setInterval(refresh, interval)
  document.addEventListener('visibilitychange', refresh)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  document.removeEventListener('visibilitychange', refresh)
})
</script>
<style scoped>
button.notifications {
  display: flex; padding: 10px; align-items: center; gap: 8px; margin: 16px 0 -12px;
  text-decoration: none; text-align: left; border-radius: 8px; background: #1d394d;
}
.notifications:hover { background: #26506a; }
svg { width: 18px; flex-shrink: 0; color: #95ecdf; }
b { font-size: 12px; padding: 3px 7px; color: #06483d; background: #a0efde; border-radius: 20px; margin-left: auto; }
p { line-height: 1.55; color: #435568; font-size: 14px; margin: 0 0 14px; }
.notice, [role=alert] { color: #8d400b; }
article { border-top: 1px solid #d5e0e5; }
article button {
  display: flex; align-items: center; gap: 10px; justify-content: space-between; padding: 14px 4px; font: inherit;
  color: #102537; text-align: left; border: 0; background: white; width: 100%; cursor: pointer;
}
article button:hover { color: #08695e; }
small { color: #526576; font-size: 13px; display: block; margin-top: 4px; }
.report { background: #f3f7fa; padding: 16px; border-radius: 10px; margin-bottom: 12px; }
.report strong { color: #08695e; font-size: 15px; }
.report p { white-space: pre-line; margin-top: 4px; }
.report section:last-child p { margin-bottom: 0; }
</style>
