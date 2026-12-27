<template>
  <StatsDialog :title="heading" :subtitle="target?.code || 'Микроклональное размножение'" @close="$emit('close')">
    <form class="mp-form" @submit.prevent="submit">
      <template v-if="type === 'batch'">
        <label>Код партии *<input v-model.trim="form.code" required maxlength="80" /></label>
        <label>Название среды *<input v-model.trim="form.title" required maxlength="200" /></label>
        <label>Дата приготовления *<input type="date" v-model="form.date" required :max="options.today" /></label>
        <label>Кто приготовил *
          <select v-model="form.prepared_by" required>
            <option value="" disabled>Выберите сотрудника</option>
            <option v-for="person in options.users" :key="person.id" :value="person.id">{{ personLabel(person) }}</option>
          </select>
        </label>
      </template>

      <template v-else-if="type === 'cost'">
        <label>Категория *
          <select v-model="form.kind" required @change="movement = null; fromStock = false">
            <option v-for="k in options.kinds" :key="k.id" :value="k.id">{{ k.name }}</option>
          </select>
        </label>
        <label v-if="fromStock">Дата списания<input type="date" disabled :value="movement?.date || ''" /></label>
        <label v-else>Дата расхода *<input type="date" v-model="form.date" :min="target.date" required :max="options.today" /></label>
        <label v-if="form.kind === 'material'" class="mp-full mp-check">
          <input type="checkbox" v-model="fromStock" @change="movement = null" />
          Связать с проведённым расходом на складе
        </label>
        <PlantLookup v-if="fromStock" class="mp-full" v-model="movement" kind="movements" :since="target.date"
                     label="Складская операция *" placeholder="Код или название" />
        <template v-else>
          <label class="mp-full">Статья расхода *<input v-model.trim="form.title" required maxlength="200" /></label>
          <label>Количество *<input v-model.trim="form.quantity" required inputmode="decimal" pattern="[0-9]{1,8}([.,][0-9]{1,4})?" title="До 8 цифр и 4 знаков после запятой" /></label>
          <label>Единица учёта *<input v-model.trim="form.unit" required maxlength="20" placeholder="шт, ч, мл…" /></label>
        </template>
        <label>Цена за единицу, ₽ *
          <input v-model.trim="form.price" required inputmode="decimal" pattern="[0-9]{1,10}([.,][0-9]{1,2})?" title="До 2 знаков после запятой" placeholder="0,00" />
        </label>
        <div class="mp-cost-info">Итого <strong>{{ estimate }}</strong></div>
        <small class="mp-full">{{ fromStock ? 'Позиция уже списана. Склад останется без изменений.' : 'Запись учитывается в затратах. Остатки на складе не изменятся.' }}</small>
      </template>

      <template v-else>
        <template v-if="creating">
          <label>Код образца *<input v-model.trim="form.code" required maxlength="80" /></label>
          <label>Дата регистрации *<input type="date" v-model="form.date" required :max="options.today" :min="parent?.date" /></label>
          <label>Культура *<input v-model.trim="form.crop" required maxlength="160" /></label>
          <label>Сорт<input v-model.trim="form.variety" maxlength="160" /></label>
          <label>Каталожный номер<input v-model.trim="form.catalogue" maxlength="160" /></label>
          <label>Происхождение<input v-model.trim="form.origin" maxlength="240" /></label>
          <PlantLookup class="mp-full" v-model="parent" label="Исходный образец" placeholder="Код или культура" />
        </template>
        <PlantLookup class="mp-full" v-model="batch" kind="batches" label="Партия среды" placeholder="Код или название партии" />
        <label>Ответственный *
          <select v-model="form.owner" required>
            <option value="" disabled>Выберите сотрудника</option>
            <option v-for="person in options.users" :key="person.id" :value="person.id">{{ personLabel(person) }}</option>
          </select>
        </label>
        <label>Место хранения<input v-model.trim="form.location" maxlength="240" placeholder="Помещение, стеллаж, полка" /></label>
        <label>Состояние *
          <select v-model="form.status" required>
            <option v-for="s in options.statuses" :key="s.id" :value="s.id">{{ s.name }}</option>
          </select>
        </label>
        <label>Количество, шт *
          <input v-model.number="form.quantity" type="number" inputmode="numeric" required :min="creating ? 1 : 0" max="1000000000" step="1" />
        </label>
      </template>

      <label class="mp-full">Примечание<textarea v-model.trim="form.note" rows="2" maxlength="2000" /></label>
      <label v-if="type === 'edit'" class="mp-full">Что изменилось<textarea v-model.trim="form.comment" rows="2" maxlength="2000" placeholder="Пояснение для истории образца" /></label>
      <p v-if="error" class="error mp-full" role="alert">{{ error }}</p>
      <footer class="mp-full">
        <button type="button" class="mp-btn" :disabled="saving" @click="$emit('close')">Отмена</button>
        <button class="primary" :disabled="saving || (fromStock && !movement)">{{ saving ? 'Сохраняем…' : action }}</button>
      </footer>
    </form>
  </StatsDialog>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { postApi } from '../../services/api'
import StatsDialog from '../natcenter/StatsDialog.vue'
import PlantLookup from './PlantLookup.vue'
import { api, estimatedCost } from './plants'
import { requestUid } from '../../services/requestUid'

const props = defineProps({ type: String, options: Object, target: Object })
const emit = defineEmits(['close', 'saved'])
const { type, options, target } = props
const [heading, action] = {
  card: ['Новый образец', 'Создать паспорт'],
  child: ['Дочерний образец', 'Создать паспорт'],
  batch: ['Новая партия среды', 'Создать партию'],
  edit: ['Изменить карточку', 'Сохранить изменения'],
  cost: ['Новый расход', 'Сохранить расход']
}[type]
const creating = ['card', 'child'].includes(type)
const current = type === 'edit' ? target : null
const source = type === 'child' ? target : null
const parent = ref(source)
const batch = ref(current?.batch || null)
const fromStock = ref(false)
const movement = ref(null)
const error = ref('')
const saving = ref(false)
const form = reactive({
  code: '', crop: source?.crop || '', variety: source?.variety || '', catalogue: source?.catalogue || '',
  origin: source?.origin || '', date: options.today, location: current?.location || '', owner: current?.owner.id || options.user,
  status: current?.status || 'active', quantity: current?.quantity ?? 1, note: current?.note || '', comment: '',
  title: '', prepared_by: options.user, price: '', unit: '', kind: 'material',
})
function personLabel(person) {
  return person.username && person.username !== person.name ? person.name + ' · ' + person.username : person.name
}
const normalize = v => String(v).replace(',', '.')
const estimate = computed(() => estimatedCost(fromStock.value ? movement.value?.quantity : form.quantity, form.price))

function request() {
  const { code, crop, variety, catalogue, origin, date, location, owner, status, quantity, note, comment,
          title, prepared_by, price, unit, kind } = form
  if (type === 'batch') return ['batches/', { code, title, prepared_by, date, note }]
  if (type === 'cost') {
    const subject = target.token ? { card: target.token } : { batch: target.id }
    const fields = fromStock.value ? { movement: movement.value.id } : { title, quantity: normalize(quantity), unit, date }
    return ['costs/', { ...subject, ...fields, kind, note, price: normalize(price) }]
  }
  const fields = { location, owner, status, quantity, note, batch: batch.value?.id ?? null }
  if (creating) return ['', { ...fields, code, crop, variety, catalogue, origin, date, parent: parent.value?.token ?? null }]
  return [target.token + '/', { ...fields, revision: target.revision, comment }]
}

let last, uid
async function submit() {
  if (saving.value || (fromStock.value && !movement.value)) return
  const [path, body] = request()
  const key = JSON.stringify(body)
  if (key !== last) uid = requestUid()
  last = key
  saving.value = true
  error.value = ''
  try {
    const result = await postApi(api + path, { ...body, uid })
    emit('saved', result)
  } catch (e) {
    error.value = e.message
  } finally { saving.value = false }
}
</script>

<style scoped>
.mp-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; align-items: end; }
.mp-full { grid-column: 1 / -1; }
.mp-form .mp-check { display: flex; align-items: center; gap: 9px; }
.mp-cost-info { display: flex; gap: 12px; align-items: center; justify-content: space-between; padding: 11px 14px; background: #e9f7f4; color: #075e55; border-radius: 8px; }
footer { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
@media (max-width: 580px) {
  .mp-form { grid-template-columns: minmax(0, 1fr); }
  footer button { flex: 1 1 120px; }
}
</style>
