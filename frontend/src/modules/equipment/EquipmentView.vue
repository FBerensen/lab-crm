<template>
  <div>
    <h1>Запись на приборы</h1>
    <form class="card" @submit.prevent="createBooking">
      <h3>Новая запись</h3>
      <p v-if="timeZone">Часовой пояс лаборатории — {{ timeZone }}</p>
      <div class="fields">
        <label>Прибор
          <select v-model="bookingForm.instrument_id" required>
            <option disabled :value="null">Выберите прибор</option>
            <option v-for="inst in instruments" :key="inst.id" :value="inst.id"
                    :disabled="inst.status !== 'active'">
              {{ inst.name }} · {{ inst.status === 'active' ? inst.room : inst.status_label }}
            </option>
          </select>
        </label>
        <label>Начало
          <input v-model="bookingForm.start_time" type="datetime-local" required />
        </label>
        <label>Окончание
          <input v-model="bookingForm.end_time" type="datetime-local" required />
        </label>
        <label>Цель записи
          <input v-model.trim="bookingForm.purpose" maxlength="240" required />
        </label>
      </div>
      <button class="primary" type="submit" :disabled="saving || !bookingForm.instrument_id">
        {{ saving ? 'Сохраняем…' : 'Забронировать' }}
      </button>
      <span role="status" :class="{ error: failed }">{{ statusMsg }}</span>
    </form>

    <div class="card">
      <h3 style="margin-top: 0;">Приборы лаборатории ({{ instruments.length }})</h3>
      <table>
        <thead>
          <tr>
            <th>Код</th>
            <th>Прибор</th>
            <th>Комната</th>
            <th>Тип</th>
            <th>Градиент</th>
            <th>Статус</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="i in instruments" :key="i.id">
            <td><code>{{ i.code }}</code></td>
            <td><strong>{{ i.name }}</strong></td>
            <td>{{ i.room }}</td>
            <td>{{ i.kind }}</td>
            <td>{{ i.gradient_label }}</td>
            <td>{{ i.status_label }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="card">
      <h3 style="margin-top: 0;">Текущие и ближайшие записи ({{ bookings.length }})</h3>
      <table>
        <thead>
          <tr>
            <th>Прибор</th>
            <th>Сотрудник</th>
            <th>Начало</th>
            <th>Окончание</th>
            <th>Цель / Программа</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="b in bookings" :key="b.id">
            <td><strong>{{ b.instrument }}</strong></td>
            <td>{{ b.user }}</td>
            <td>{{ b.start_time.replace('T', ' ').slice(0, 16) }}</td>
            <td>{{ b.end_time.replace('T', ' ').slice(0, 16) }}</td>
            <td>{{ b.purpose }}</td>
          </tr>
          <tr v-if="!bookings.length"><td colspan="5" style="color: #64748b;">Записей пока нет</td></tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { fetchApi, postApi } from '../../services/api'

const instruments = ref([])
const bookings = ref([])
const statusMsg = ref('')
const timeZone = ref('')
const saving = ref(false)
const failed = ref(false)

const bookingForm = reactive({
  instrument_id: null,
  start_time: '',
  end_time: '',
  purpose: ''
})

async function loadEquipment() {
  try {
    const data = await fetchApi('/api/equipment/')
    instruments.value = data.instruments || []
    bookings.value = data.bookings || []
    timeZone.value = data.time_zone
    const available = instruments.value.filter(item => item.status === 'active')
    if (!available.some(item => item.id === bookingForm.instrument_id)) {
      bookingForm.instrument_id = available[0]?.id ?? null
    }
    if (!available.length) statusMsg.value = 'Сейчас нет доступных приборов.'
  } catch (error) {
    statusMsg.value = error.message
  }
}

async function createBooking() {
  if (saving.value) return
  saving.value = true
  failed.value = false
  statusMsg.value = ''
  try {
    await postApi('/api/equipment/', bookingForm)
    statusMsg.value = 'Запись создана.'
    bookingForm.start_time = ''
    bookingForm.end_time = ''
    bookingForm.purpose = ''
    await loadEquipment()
  } catch (error) {
    failed.value = true
    statusMsg.value = error.message
  } finally {
    saving.value = false
  }
}

onMounted(loadEquipment)
</script>

<style scoped>
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(210px, 100%), 1fr)); gap: 14px; margin-bottom: 20px; }
label { display: grid; gap: 6px; min-width: 0; font-size: 13px; font-weight: 600; }
input, select { font: inherit; font-weight: 400; color: #102537; background: white; width: 100%; min-width: 0; box-sizing: border-box; border: 1px solid #bacbd4; border-radius: 6px; padding: 10px 8px; height: 42px; }
p { color: #475569; font-size: 14px; }
[role="status"] { display: inline-block; padding: 8px 12px; font-size: 14px; }
</style>
