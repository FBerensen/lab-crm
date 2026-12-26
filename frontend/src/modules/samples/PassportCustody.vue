<template>
  <section class="custody" aria-label="Хранение образца" :aria-busy="busy">
    <div v-if="data" class="location" :class="{ issued: data.issued }">
      <div>
        <span>{{ data.issued ? 'Выдано сотруднику' : 'Место хранения' }}</span>
        <strong>{{ data.holder || data.state.location || 'Место ещё не указано' }}</strong>
        <small v-if="data.issued && data.state.location">
          В карточке уже указано место «{{ data.state.location }}». Проверьте его при возврате.
        </small>
      </div>
      <div v-if="data.can_edit && !stale" class="actions">
        <button v-if="data.issued" class="primary" :disabled="busy" @click="start('return')">Оформить возврат</button>
        <template v-else>
          <button :disabled="busy" @click="start('issue')">Выдать</button>
          <button class="primary" :disabled="busy" @click="start('move')">
            {{ data.state.location ? 'Переместить' : 'Указать место' }}
          </button>
        </template>
      </div>
    </div>

    <form v-if="data && action && !stale" @submit.prevent="save">
      <h3>{{ titles[action] }}</h3>
      <div class="fields">
        <label v-if="action === 'issue'">Получатель
          <select v-model="choice" required :disabled="busy || !data.people.length">
            <option value="" disabled>Выберите коллегу</option>
            <option v-for="person in data.people" :key="person.id" :value="person.id">{{ person.label }}</option>
          </select>
          <small v-if="!data.people.length">Нет доступных коллег. Проверьте состав лаборатории.</small>
        </label>
        <label v-else>Куда поместить
          <select v-model="choice" required :disabled="busy || !places.length">
            <option value="" disabled>Выберите место</option>
            <option v-for="place in places" :key="place.id" :value="place.id">{{ place.name }}</option>
          </select>
          <small v-if="!places.length">Нет доступных мест. Администратор может добавить их в справочник.</small>
        </label>
        <label>Дата операции
          <input v-model="day" type="date" :min="data.earliest" :max="data.today" required :disabled="busy" />
        </label>
      </div>
      <label>Комментарий
        <input v-model.trim="comment" maxlength="500" placeholder="Например, отметка на коробке" :disabled="busy" />
      </label>
      <div class="actions">
        <button type="submit" class="primary" :disabled="busy || !choice || stale">{{ submitLabels[action] }}</button>
        <button type="button" :disabled="busy" @click="cancel">Отмена</button>
      </div>
    </form>
    <p v-if="error" class="error" role="alert">
      {{ error }}
      <button v-if="!data || stale" :disabled="busy" @click="load()">Обновить журнал</button>
    </p>
    <p v-else-if="!data && busy" role="status">Загружаем журнал хранения…</p>
    <p v-else-if="notice" role="status">{{ notice }}</p>

    <template v-if="data">
      <h3>История хранения</h3>
      <p v-if="!data.rows.length">Перемещений, выдач и возвратов пока нет.</p>
      <ol v-else>
        <li v-for="row in data.rows" :key="row.revision">
          <div class="event">
            <time :datetime="row.day">{{ formatDay(row.day) }}</time>
            <b :class="row.action">{{ row.label }}</b>
          </div>
          <div>
            <strong v-if="row.action === 'return'">{{ row.recipient }} → {{ row.target }}</strong>
            <strong v-else>{{ row.source || 'Место не указано' }} → {{ row.target || row.recipient }}</strong>
            <small>Автор записи — {{ row.actor }} · {{ formatTime.format(new Date(row.created_at)) }}</small>
            <p v-if="row.comment">{{ row.comment }}</p>
          </div>
        </li>
      </ol>
      <button v-if="data.before && !stale" :disabled="busy" @click="load(data.before)">Ещё записи</button>
    </template>
  </section>
</template>

<script setup>
import { computed, ref, shallowRef, watch } from 'vue'
import { fetchApi, postApi } from '../../services/api'

const props = defineProps({ sampleId: { type: Number, required: true } })
const emit = defineEmits(['changed'])
const endpoint = computed(() => '/api/passports/sample/' + props.sampleId + '/custody/')
const titles = { issue: 'Выдача образца', return: 'Возврат образца', move: 'Размещение образца' }
const submitLabels = { issue: 'Подтвердить выдачу', return: 'Подтвердить возврат', move: 'Сохранить место' }
const formatDay = day => day.split('-').reverse().join('.')
const formatTime = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })
const data = shallowRef(null)
const action = ref('')
const choice = ref('')
const day = ref('')
const comment = ref('')
const busy = ref(false)
const stale = ref(false)
const error = ref('')
const notice = ref('')
const places = computed(() => (data.value?.places || []).filter(
  place => action.value === 'return' || place.id !== data.value.state.place_id
))
let request = 0

function cancel() {
  action.value = ''
  notice.value = ''
  error.value = ''
}
function start(kind) {
  cancel()
  action.value = kind
  day.value = data.value.today
  comment.value = ''
  choice.value = ''
}

async function load(before = null) {
  const token = ++request
  busy.value = true
  error.value = ''
  try {
    const result = await fetchApi(endpoint.value + (before ? '?before=' + before : ''), { silent: true })
    if (token !== request) return
    if (before) {
      data.value = { ...data.value, rows: [...data.value.rows, ...result.rows], before: result.before }
    } else {
      action.value = ''
      stale.value = false
      data.value = result
    }
  } catch (e) {
    if (token === request) {
      error.value = e.message
      if (!before) stale.value = true
    }
  } finally {
    if (token === request) busy.value = false
  }
}

async function save() {
  if (busy.value || !choice.value || stale.value) return
  const token = ++request
  busy.value = true
  error.value = ''
  try {
    await postApi(endpoint.value, {
      state: data.value.state, action: action.value, day: day.value, comment: comment.value,
      [action.value === 'issue' ? 'recipient' : 'destination']: choice.value
    })
    if (token !== request) return
    cancel()
    notice.value = 'Запись сохранена.'
    emit('changed')
    await load()
  } catch (e) {
    if (token === request) {
      error.value = e.message
      stale.value = e.status === 409
    }
  } finally {
    if (token === request) busy.value = false
  }
}

watch(() => props.sampleId, () => {
  cancel()
  data.value = null
  load()
}, { immediate: true })
</script>

<style scoped>
.custody { container-type: inline-size; font-size: 14px; overflow-wrap: anywhere; }
.location, .actions, .event { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.location { justify-content: space-between; gap: 14px; padding: 16px; background: #e7f7f1; border-radius: 12px; }
.location.issued { background: #fff4e6; }
.location span, small, time { display: block; color: #526576; font-size: 13px; font-weight: 400; }
.location strong { display: block; font-size: 17px; margin-top: 5px; }
h3 { font-size: 16px; margin: 20px 0 10px; }
p { color: #526576; line-height: 1.45; }
.error { color: #9f1239; }
[role=status] { color: #08695e; }
form { display: grid; gap: 12px; border-bottom: 1px solid #dfe7ef; padding: 0 0 16px; }
form h3 { margin-bottom: 0; }
.fields { display: grid; grid-template-columns: minmax(0, 1fr) 165px; gap: 12px; }
label { display: grid; align-content: start; gap: 6px; min-width: 0; font-size: 13px; font-weight: 600; }
button, input, select {
  font: inherit; font-size: 14px; border-radius: 9px; padding: 10px 12px; min-width: 0; box-sizing: border-box;
}
button:not(.primary), input, select { background: white; color: #102537; border: 1px solid #bacbd4; }
input, select { width: 100%; font-weight: 400; }
button { cursor: pointer; font-weight: 600; }
button:enabled:not(.primary):hover { border-color: #087c71; color: #08695e; }
button:disabled { cursor: default; opacity: .6; }
ol { list-style: none; padding: 0; margin: 0; }
li { display: grid; grid-template-columns: 220px minmax(0, 1fr); align-items: start; gap: 12px; padding: 14px 0; }
li + li { border-top: 1px solid #e5ecf1; }
.event b { border-radius: 30px; background: #ebf1ff; color: #294d98; padding: 4px 9px; font-size: 12px; }
.event .issue { background: #fff0df; color: #874208; }
.event .return { background: #e5f7f0; color: #08695e; }
li p, small { margin: 5px 0 0; }
@container (max-width: 570px) {
  .fields, li { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .location { padding: 12px; }
  .actions { width: 100%; }
  .actions button { flex: 1 1 auto; }
}
</style>
