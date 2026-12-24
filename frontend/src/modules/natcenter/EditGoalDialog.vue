<template>
  <dialog ref="dialog" aria-labelledby="goal-dialog-title" @cancel.prevent="close">
    <header>
      <div>
        <h2 id="goal-dialog-title">План на {{ plan.year }} год</h2>
        <small v-if="plan.updated_by">Последняя правка · {{ plan.updated_by }} · {{ updated }}</small>
        <small v-else>Выделение ДНК по карточкам образцов</small>
      </div>
      <button type="button" class="close" aria-label="Закрыть" :disabled="saving" @click="close">×</button>
    </header>
    <form :aria-busy="saving" @submit.prevent="save">
      <div class="body">
        <label>Общий план на год, образцов
          <input v-model.number="target" autofocus type="number" step="1" min="1" :max="limit"
                 name="target" required :disabled="saving" inputmode="numeric" />
        </label>
        <h3>План по культурам</h3>
        <small>Можно распределить весь план или его часть. Выберите культуру из списка или введите новую.</small>
        <datalist id="goal-cultures">
          <option v-for="name in plan.choices" :key="name" :value="name" />
        </datalist>
        <div v-for="(row, index) in crops" :key="row.key" class="crop">
          <label>Культура
            <input v-model="row.crop" list="goal-cultures" maxlength="120" type="text"
                   :name="'crop-' + row.key" required :disabled="saving" />
          </label>
          <label>Образцов
            <input v-model.number="row.target" type="number" step="1" min="1" :max="limit"
                   inputmode="numeric" required :disabled="saving" />
          </label>
          <button type="button" class="remove" :aria-label="'Удалить культуру ' + (row.crop || index + 1)"
                  :disabled="saving" @click="crops.splice(index, 1)">×</button>
        </div>
        <button type="button" class="add" :disabled="saving" @click="add">+ Добавить культуру</button>
        <p v-if="issue" class="error" role="alert">{{ issue }}</p>
        <p v-else-if="crops.length && target" class="remaining">
          Распределено {{ allocated.toLocaleString('ru-RU') }} из {{ target.toLocaleString('ru-RU') }}
        </p>
      </div>
      <footer>
        <p v-if="error" class="error" role="alert">
          {{ error }} <template v-if="conflict">При обновлении ваши несохранённые правки будут сброшены.</template>
        </p>
        <button type="button" :disabled="saving" @click="close">Отмена</button>
        <button v-if="conflict" class="primary" type="button" @click="emit('reload')">Обновить план</button>
        <button v-else class="primary" type="submit" :disabled="saving || !!issue">
          {{ saving ? 'Сохраняем…' : 'Сохранить план' }}
        </button>
      </footer>
    </form>
  </dialog>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { postApi } from '../../services/api'

const props = defineProps({ plan: { type: Object, required: true } })
const emit = defineEmits(['close', 'saved', 'reload'])
const limit = 2147483647
const target = ref(props.plan.target || '')
const crops = ref(props.plan.crops.map(({ crop, target }, key) => ({ crop, target, key })))
let sequence = crops.value.length
const dialog = ref(null)
const saving = ref(false)
const error = ref('')
const conflict = ref(false)
const updated = computed(() => new Date(props.plan.updated_at).toLocaleString('ru-RU', {
  dateStyle: 'short', timeStyle: 'short'
}))
const allocated = computed(() => crops.value.reduce((sum, row) => sum + Number(row.target), 0))
const issue = computed(() => {
  const names = new Set()
  for (const row of crops.value) {
    const name = row.crop.normalize('NFC').trim().replace(/\s+/g, ' ').toLowerCase()
    if (name && names.has(name)) return 'Для каждой культуры оставьте одну строку.'
    names.add(name)
  }
  if (target.value && allocated.value > target.value) return 'Сумма по культурам превышает общий план.'
  return ''
})

onMounted(() => dialog.value.showModal())
onBeforeUnmount(() => dialog.value.close())

async function add() {
  const key = sequence++
  crops.value.push({ key, crop: '', target: '' })
  await nextTick()
  dialog.value?.querySelector('[name="crop-' + key + '"]')?.focus()
}

function close() {
  if (!saving.value) emit('close')
}

async function save() {
  if (saving.value || conflict.value || issue.value) return
  saving.value = true
  error.value = ''
  try {
    const saved = await postApi('/api/natcenter/goals/', {
      year: props.plan.year,
      revision: props.plan.revision,
      target: target.value,
      crops: crops.value.map(row => ({ crop: row.crop.trim(), target: row.target }))
    })
    emit('saved', saved)
  } catch (e) {
    conflict.value = e.status === 409
    error.value = e.message
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
@import './dialogs.css';
dialog[open], form { display: flex; flex-direction: column; }
dialog[open] { width: min(540px, calc(100vw - 24px)); max-height: min(92dvh, calc(100dvh - 24px)); }
form { min-height: 0; font-size: 14px; }
.body { overflow-y: auto; overscroll-behavior: contain; }
label { display: grid; gap: 6px; min-width: 0; font-weight: 600; }
input {
  font: inherit; font-weight: 400; font-size: 16px; box-sizing: border-box;
  width: 100%; min-width: 0; border: 1px solid #bacbd4; color: #102537;
  background: white; border-radius: 8px; height: 42px; padding: 8px 10px;
}
h3 { margin: 20px 0 4px; font-size: 15px; }
small { line-height: 1.5; }
.crop { display: grid; grid-template-columns: minmax(0, 1fr) 28% 38px; gap: 10px; align-items: end; margin-top: 14px; }
button.remove { height: 42px; font-size: 22px; line-height: 1; padding: 0; color: #9f1239; }
button.add { color: #08695e; margin-top: 14px; font-weight: 600; }
.remaining { color: #475569; margin-bottom: 0; }
footer { margin-top: 0; border-top: 1px solid #e1e9ee; padding: 14px 20px; }
footer p { flex-basis: 100%; margin: 0; }
@media (max-width: 520px) {
  .body, header, footer { padding: 14px; }
  .crop { gap: 6px; grid-template-columns: minmax(0, 1fr) 33% 34px; }
  .crop label { font-size: 13px; }
  footer { gap: 8px; }
  footer button { padding: 10px 12px; }
}
</style>
