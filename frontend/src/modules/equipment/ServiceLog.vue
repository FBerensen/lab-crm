<template>
  <section v-if="service.cards.length || service.records.length" class="card maintenance">
    <h2>Регламентные работы <small>Раз в 14 дней</small></h2>
    <div v-for="item in service.cards" :key="item.id" class="entry" :class="{ due: item.due }">
      <div>
        <strong>{{ item.name }} · {{ item.code }}</strong>
        <p v-if="item.last">Выполнено {{ dateText(item.last) }} · Следующая дата {{ dateText(item.next) }}</p>
        <p v-else>В журнале ещё нет отметок</p>
        <b v-if="item.due" role="status">{{ item.last ? 'Пора провести регламентные работы' : 'Укажите дату последнего обслуживания' }}</b>
      </div>
      <button v-if="editing !== item.id" type="button" class="start" :disabled="saving" @click="begin(item.id)">
        Отметить выполнение
      </button>
      <form v-else @submit.prevent="save(item.id)">
        <label>Дата выполнения
          <input v-model="performed" type="date" :max="today" required :disabled="saving" />
        </label>
        <button type="submit" class="primary" :disabled="saving">Сохранить</button>
        <button type="button" class="cancel" :disabled="saving" @click="editing = null">Отмена</button>
      </form>
    </div>
    <p v-if="message" role="status" :class="{ error: failed }">{{ message }}</p>
    <details v-if="service.records.length">
      <summary>Журнал работ</summary>
      <div v-for="row in service.records" :key="row.id" class="record">
        <time :datetime="row.date">{{ dateText(row.date) }}</time>
        <span>{{ row.instrument }} · {{ row.code }}</span>
        <strong>{{ row.actor }}</strong>
      </div>
      <div v-if="service.pages > 1" class="pages">
        <button type="button" :disabled="service.page < 2" @click="emit('page', service.page - 1)">Назад</button>
        {{ service.page }} из {{ service.pages }}
        <button type="button" :disabled="service.page >= service.pages" @click="emit('page', service.page + 1)">Далее</button>
      </div>
    </details>
  </section>
</template>

<script setup>
import { ref } from 'vue'
import { postApi } from '../../services/api'
import { dateText, endpoint } from './schedule.js'

const props = defineProps({ service: Object, today: String })
const emit = defineEmits(['updated', 'page'])
const editing = ref(null)
const performed = ref('')
const saving = ref(false)
const failed = ref(false)
const message = ref('')

function begin(id) {
  editing.value = id
  performed.value = props.today
  message.value = ''
}

async function save(id) {
  if (saving.value) return
  saving.value = true
  failed.value = false
  message.value = ''
  try {
    const data = await postApi(endpoint, { action: 'service', instrument_id: id, performed_on: performed.value })
    message.value = data.created ? 'Выполнение отмечено.' : 'За эту дату уже есть отметка. Повтор не добавлен.'
    editing.value = null
    emit('updated')
  } catch (e) {
    failed.value = true
    message.value = e.message
  } finally { saving.value = false }
}
</script>

<style scoped>
.maintenance { font-size: 14px; overflow-wrap: anywhere; }
h2 { margin: 0 0 14px; font-size: 19px; }
small { font-size: 13px; font-weight: 500; color: #536978; margin-left: 8px; }
.entry, .record, form, .pages { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.entry { justify-content: space-between; background: #eaf6f3; color: #115c52; border-radius: 12px; padding: 14px 16px; margin-top: 8px; }
.entry.due { background: #fff3da; color: #824011; }
.entry p { margin: 5px 0; }
button, input { font: inherit; border: 1px solid #bdcdd0; padding: 8px 11px; border-radius: 8px; background: white; color: #10584e; cursor: pointer; }
button { font-weight: 620; }
button.primary { background: #067368; color: white; }
button:disabled { opacity: .5; cursor: default; }
form { align-items: end; gap: 8px; }
label { display: grid; gap: 4px; font-size: 13px; }
details { margin-top: 14px; }
summary { cursor: pointer; font-weight: 600; color: #096459; padding-block: 4px; }
.record { padding-block: 10px; border-bottom: 1px solid #e8eef3; color: #354e63; }
.record strong { margin-left: auto; }
.pages { margin-top: 10px; justify-content: flex-end; }
</style>
