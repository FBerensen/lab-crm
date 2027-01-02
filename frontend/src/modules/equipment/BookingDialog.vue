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
        <div class="manual">
          <div class="time-fields">
            <label>Дата<input v-model="day" type="date" min="0001-01-01" max="9998-12-31" required /></label>
            <label>Начало
              <input v-model="from" type="text" inputmode="numeric" placeholder="ЧЧ:ММ" maxlength="5" required
                     autocomplete="off" aria-describedby="clock-tip" :aria-invalid="!!from && !parseClock(from)"
                     @focus="$event.target.select()" @blur="from = parseClock(from) || from" />
            </label>
            <label>Окончание
              <input :value="until" type="text" inputmode="numeric" placeholder="ЧЧ:ММ" maxlength="5" required
                     autocomplete="off" aria-describedby="clock-tip" :aria-invalid="!!until && !parseClock(until)"
                     @focus="$event.target.select()" @input="setEnd($event.target.value)" @blur="until = parseClock(until) || until" />
            </label>
          </div>
          <p id="clock-tip">Введите время вручную, например 9, 09:15 или 0915.</p>
          <label class="overnight">
            <input type="checkbox" :checked="endDate !== null" @change="chooseEndDate($event.target.checked ? shiftDay(day, 1) : null)" />
            Окончание в другой день
          </label>
          <label v-if="endDate !== null">Дата окончания
            <input :value="endDate" type="date" :min="shiftDay(day, 1)" max="9998-12-31" required @input="chooseEndDate($event.target.value)" />
          </label>
        </div>
        <div class="duration" role="group" aria-labelledby="duration-title">
          <strong id="duration-title">Длительность</strong>
          <div class="choices">
            <button type="button" v-for="[minutes, label] in presets" :key="minutes"
                    :disabled="!startTime" :aria-pressed="duration === minutes" @click="setDuration(minutes)">{{ label }}</button>
            <label class="custom">
              <input aria-label="Длительность в минутах" type="number" min="1" step="1" inputmode="numeric"
                     :disabled="!startTime" :value="duration" required @input="setDuration($event.target.valueAsNumber)" /> мин
            </label>
          </div>
        </div>
        <section v-if="day" class="reservations" aria-live="polite">
          <strong><UiIcon name="equipment" /> Записи на {{ dateText(day) }}<template v-if="span > 1"> – {{ dateText(shiftDay(day, span - 1)) }}</template></strong>
          <p v-if="problem" class="error">{{ problem }}</p>
          <p v-else-if="!schedule">Проверяем расписание…</p>
          <p v-else-if="!schedule.total">На выбранные даты записей нет.</p>
          <template v-else>
            <div v-for="row in schedule.bookings" :key="row.id" class="busy" :class="{ overlaps: overlaps(row) }">
              <span>{{ interval(row) }}</span><b>{{ row.name }}</b>
            </div>
          </template>
          <p v-if="lengthInDays > 7">Показаны первые семь дней. При сохранении проверим весь период.</p>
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
      <p v-else-if="(from && !parseClock(from)) || (until && !parseClock(until))" class="error" role="alert">Укажите время от 00:00 до 23:59.</p>
      <p v-else-if="invalidTime" class="error" role="alert">Окончание должно быть позже начала. Для ночной записи выберите другую дату окончания.</p>
      <p v-else-if="conflict" class="error" role="alert">{{ conflict.mine ? 'Вы уже записаны' : 'В это время уже есть запись · ' + conflict.name }} ({{ interval(conflict) }}). Выберите другое время.</p>
      <footer>
        <button type="button" class="cancel" :disabled="saving" @click="dialog.close()">Отмена</button>
        <button class="primary" type="submit" :disabled="!canSubmit">{{ saving ? 'Сохраняем…' : form.activity ? 'Записаться' : 'Забронировать' }}</button>
      </footer>
    </form>
  </dialog>
</template>

<script setup>
import { computed, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import UiIcon from '../../components/UiIcon.vue'
import { fetchApi, postApi } from '../../services/api'
import { clock, dateText, dayOf, endpoint, instrumentTitle, minutesBetween, readRange, shiftDay, suggestedStart } from './schedule.js'
import { parseClock, useBookingTime } from './bookingTime.js'

const props = defineProps({ instruments: Array, initial: Object, timeZone: String, activities: Array, supplies: Array })
const emit = defineEmits(['close', 'created', 'refresh'])
const dialog = ref(null)
const schedule = shallowRef(null)
const saving = ref(false)
const message = ref('')
const problem = ref('')
const presets = [[30, '30 мин'], [60, '1 ч'], [90, '1 ч 30 мин'], [120, '2 ч'], [180, '3 ч']]
const start = props.initial.start || suggestedStart(props.initial.day, props.initial.now)
const { day, from, until, endDate, startTime, endTime, duration, setDuration, setEnd, chooseEndDate } = useBookingTime(start)
const form = reactive({
  ...(props.initial.activity ? { activity: props.initial.activity, checklist: [] } : { instrument_id: props.initial.instrument_id }),
  start_time: startTime, end_time: endTime, purpose: props.initial.purpose,
})
const invalidTime = computed(() => form.end_time && form.start_time && form.end_time <= form.start_time)
const lengthInDays = computed(() => Math.max(1, Math.ceil(minutesBetween(day.value + 'T00:00', form.end_time) / 1440)))
const span = computed(() => Math.min(7, lengthInDays.value))
const conflict = computed(() => schedule.value?.bookings.find(overlaps))
const canSubmit = computed(() => !saving.value && !conflict.value && !invalidTime.value &&
  form.start_time && form.end_time && !!duration.value && !!(schedule.value || problem.value))

function overlaps(row) {
  if (form.activity && !row.mine) return false
  return form.start_time && form.end_time && form.end_time > form.start_time &&
    row.start_time.slice(0, 16) < form.end_time && row.end_time.slice(0, 16) > form.start_time
}
function interval(row) {
  const format = time => (dayOf(time) === day.value ? '' : dateText(time) + ' ') + clock(time)
  return format(row.start_time) + ' – ' + format(row.end_time)
}
watch(form, () => { message.value = '' })

let version = 0
async function checkDay() {
  const request = ++version
  schedule.value = null
  problem.value = ''
  if (!day.value) return
  try {
    const data = await readRange(fetchApi, {
      instrument: form.instrument_id, day: day.value, activity: form.activity, days: span.value,
    })
    if (version === request) schedule.value = data
  } catch (e) {
    if (version === request) problem.value = e.message
  }
}
watch([day, span, () => form.instrument_id, () => form.activity], checkDay, { immediate: true })

async function save() {
  if (!canSubmit.value) return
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
.manual { display: grid; gap: 9px; }
.time-fields { display: grid; grid-template-columns: 1.4fr 1fr 1fr; gap: 10px; }
.time-fields input[type=text] { font-size: 18px; font-weight: 600; font-variant-numeric: tabular-nums; }
.time-fields input[aria-invalid=true] { border-color: #b1324f; }
#clock-tip { font-size: 13px; color: #536978; margin: 0; }
.overnight { display: flex; align-items: center; width: fit-content; color: #345564; cursor: pointer; font-weight: 500; }
.overnight input { height: 17px; width: 17px; accent-color: #077267; margin: 0; }
.duration { font-size:14px; }
.choices { display:flex; flex-wrap:wrap; gap:6px; margin-top:7px; }
.choices button { font:inherit; font-weight:600; color:#385566; background:white; border:1px solid #c5d5df; border-radius:9px; padding:0 11px; cursor:pointer; min-height:40px; }
.choices button:hover { border-color:#088b79; }
.choices button[aria-pressed=true] { color:white; background:#077267; border-color:#077267; }
.custom { display:flex; align-items:center; gap:6px; color:#415b6e; margin-left:auto; }
.custom input { width:82px; height:40px; padding:6px 8px; }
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
  .choices { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); }
  .choices button { padding:0 3px; font-size:13px; }
  .custom { gap:3px; font-size:12px; margin:0; }
  .custom input { width:100%; min-width:0; padding:4px; }
  .times { grid-template-columns: minmax(0,1fr); }
  .time-fields { grid-template-columns: repeat(2, minmax(0,1fr)); }
  .time-fields label:first-child { grid-column: 1 / -1; }
  footer { flex-wrap: wrap; }
  footer button { flex: 1; font-size: 14px; }
}
</style>
