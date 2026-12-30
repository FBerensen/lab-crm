<template>
  <dialog ref="dialog" aria-labelledby="booking-title" @cancel="saving && $event.preventDefault()" @close="emit('close')">
    <form @submit.prevent="save">
      <header>
        <h2 id="booking-title">Новая запись</h2>
        <button type="button" class="close" :disabled="saving" aria-label="Закрыть" @click="dialog.close()"><UiIcon name="close" /></button>
      </header>
      <p class="zone">Время лаборатории · {{ timeZone }}</p>
      <fieldset :disabled="saving">
        <label v-if="form.activity">Вид работы
          <select v-model="form.activity" required>
            <option v-for="i in activities" :key="i.id" :value="i.id">{{ i.name }}</option>
          </select>
        </label>
        <label v-else>Прибор
          <select v-model="form.instrument_id" required>
            <option v-for="i in instruments" :key="i.id" :value="i.id">{{ instrumentTitle(i) }} · {{ i.room }}</option>
          </select>
        </label>
        <div class="times">
          <label>Начало<input v-model="form.start_time" type="datetime-local" required /></label>
          <label>Окончание<input v-model="form.end_time" type="datetime-local" required /></label>
        </div>
        <section v-if="day" class="reservations" aria-live="polite">
          <strong><UiIcon name="equipment" /> Записи на {{ dateText(day) }}</strong>
          <p v-if="problem" class="error">{{ problem }}</p>
          <p v-else-if="!schedule">Проверяем расписание…</p>
          <p v-else-if="!schedule.total">На этот день записей нет.</p>
          <template v-else>
            <div v-for="row in schedule.bookings" :key="row.id" class="busy" :class="{ overlaps: overlaps(row) }">
              <span>{{ interval(row) }}</span><b>{{ row.name }}</b>
            </div>
            <p v-if="schedule.pages > 1">Показаны первые {{ schedule.bookings.length }} записей из {{ schedule.total }}. Полный список в расписании.</p>
          </template>
        </section>
        <details v-if="form.activity" class="supplies">
          <summary>Наличие · {{ form.checklist.length }} из {{ supplies.length }} · необязательно</summary>
          <div class="times">
            <label v-for="s in supplies" :key="s.id">
              <input v-model="form.checklist" type="checkbox" :value="s.id" /> {{ s.name }}
            </label>
          </div>
        </details>
        <label>{{ form.activity ? 'Примечание (необязательно)' : 'Цель записи' }}
          <input v-model.trim="form.purpose" maxlength="240" :required="!form.activity" />
        </label>
      </fieldset>
      <p v-if="message" class="error" role="alert">{{ message }}</p>
      <p v-else-if="conflict" class="error" role="alert">В это время уже записан сотрудник {{ conflict.name }}. Выберите другое время.</p>
      <footer>
        <button type="button" class="cancel" :disabled="saving" @click="dialog.close()">Отмена</button>
        <button class="primary" type="submit" :disabled="saving || Boolean(conflict)">{{ saving ? 'Сохраняем…' : form.activity ? 'Записаться' : 'Забронировать' }}</button>
      </footer>
    </form>
  </dialog>
</template>

<script setup>
import { computed, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import UiIcon from '../../components/UiIcon.vue'
import { fetchApi, postApi } from '../../services/api'
import { clock, dateText, dayOf, endpoint, instrumentTitle, plusHour, scheduleUrl, suggestedStart } from './schedule.js'

const props = defineProps({ instruments: Array, initial: Object, timeZone: String, activities: Array, supplies: Array })
const emit = defineEmits(['close', 'created', 'refresh'])
const dialog = ref(null)
const schedule = shallowRef(null)
const saving = ref(false)
const message = ref('')
const problem = ref('')
const start = suggestedStart(props.initial.day, props.initial.now)
const form = reactive({
  ...(props.initial.activity ? { activity: props.initial.activity, checklist: [] } : { instrument_id: props.initial.instrument_id }),
  start_time: start, end_time: plusHour(start), purpose: props.initial.purpose,
})
const day = computed(() => dayOf(form.start_time))
const conflict = computed(() => schedule.value?.bookings.find(overlaps))
function overlaps(row) {
  if (form.activity && !row.mine) return false
  return form.start_time && form.end_time && form.end_time > form.start_time &&
    row.start_time.slice(0, 16) < form.end_time && row.end_time.slice(0, 16) > form.start_time
}
function interval(row) {
  const format = time => (dayOf(time) === day.value ? '' : dateText(time) + ' ') + clock(time)
  return format(row.start_time) + ' – ' + format(row.end_time)
}
watch(() => form.start_time, (value, previous) => {
  if (value && (form.end_time <= value || form.end_time === plusHour(previous))) form.end_time = plusHour(value)
})
watch(form, () => { message.value = '' })

let version = 0
async function checkDay() {
  const request = ++version
  schedule.value = null
  problem.value = ''
  if (!day.value) return
  try {
    const data = await fetchApi(scheduleUrl({ instrument: form.instrument_id, day: day.value, activity: form.activity }), { silent: true })
    if (version === request) schedule.value = data
  } catch (e) {
    if (version === request) problem.value = e.message
  }
}
watch([day, () => form.instrument_id, () => form.activity], checkDay, { immediate: true })

async function save() {
  if (saving.value || conflict.value) return
  message.value = ''
  saving.value = true
  try {
    await postApi(endpoint, form)
    emit('created', { ...form })
  } catch (e) {
    message.value = e.message
    if (e.status === 400) {
      checkDay()
      emit('refresh')
    }
  } finally { saving.value = false }
}
onMounted(() => dialog.value.showModal())
</script>

<style scoped>
dialog { box-sizing: border-box; width: min(590px, calc(100vw - 24px)); max-height: 92dvh; padding: 22px; border: 0; border-radius: 18px; color: #142f42; box-shadow: 0 24px 80px #102e4650; }
dialog::backdrop { background: #0e293a87; }
header, footer, .busy { display: flex; justify-content: space-between; gap: 10px; align-items: center; }
h2 { font-size: 21px; margin: 0; }
.close, .cancel { background: #edf4f6; color: #345564; cursor: pointer; border: 0; border-radius: 10px; font: inherit; }
.close { width: 36px; height: 36px; border-radius: 50%; }
.cancel { padding: 11px 16px; }
.zone { color: #536978; margin: 2px 0 18px; }
fieldset { display: grid; gap: 15px; padding: 0; border: 0; margin: 0; min-width: 0; }
p { font-size: 14px; line-height: 1.45; }
label { display: grid; gap: 6px; min-width: 0; font-size: 14px; font-weight: 650; }
input, select { font: inherit; font-weight: 400; color: #102537; background: white; width: 100%; min-width: 0; box-sizing: border-box; border: 1px solid #bacbd4; border-radius: 8px; padding: 9px; height: 42px; }
.times { display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap: 12px; }
.reservations { border-radius: 10px; padding: 14px; color: #325468; background: #f0f6f8; font-size: 14px; max-height: 180px; overflow: auto; }
.reservations strong { display: flex; gap: 7px; align-items: center; color: #114f4b; }
.reservations p { margin: 9px 0 0; }
.busy { padding-top: 9px; flex-wrap: wrap; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.overlaps { color: #982342; }
.supplies { font-size: 14px; color: #305568; }
.supplies summary { cursor: pointer; font-weight: 600; }
.supplies .times { margin-top: 12px; }
.supplies label { display: flex; align-items: center; cursor: pointer; font-size: 13px; font-weight: 500; }
.supplies input { width: 16px; height: 16px; margin: 0; padding: 0; }
footer { justify-content: end; margin-top: 21px; }
@media (max-width:570px) {
  dialog { padding: 15px; }
  .times { grid-template-columns: minmax(0,1fr); }
  footer { flex-wrap: wrap; }
  footer button { flex: 1; font-size: 14px; }
}
</style>
