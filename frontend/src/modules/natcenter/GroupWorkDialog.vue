<template>
  <dialog ref="dialog" aria-labelledby="group-title" @cancel.prevent="close">
    <header>
      <h2 id="group-title">Общая запись за этап</h2>
      <button type="button" class="close" aria-label="Закрыть" :disabled="saving" @click="close">×</button>
    </header>
    <form @submit.prevent="save" :aria-busy="loading || saving">
      <div class="body">
        <p class="hint">Укажите общее число образцов. Запись учитывается отдельно и не меняет отметки в карточках. Не дублируйте работу, которую уже отметили в карточках.</p>
        <p v-if="loadFailed" class="error" role="alert">{{ error }}</p>
        <p v-else-if="loading" role="status">Загружаем список исполнителей…</p>
        <template v-else>
          <label class="field">Этап
            <select v-model="stage" name="stage" required :disabled="saving">
              <option value="" disabled>Выберите этап</option>
              <option v-for="item in stages" :key="item.id" :value="item.id">{{ item.title }}</option>
            </select>
          </label>
          <div class="pair">
            <label class="field">Число образцов
              <input v-model.number="quantity" name="quantity" type="number" inputmode="numeric"
                     min="1" max="1000000" step="1" required :disabled="saving" />
            </label>
            <label class="field">Дата работы
              <input v-model="workedOn" name="worked_on" type="date" :max="today" required :disabled="saving" />
            </label>
          </div>
          <TeamPicker v-model:own="actorParticipated" v-model:ids="teamIds"
                      :users="users" :laboratory="laboratory" :disabled="saving" />
          <section v-if="duplicate" ref="warning" class="warning" tabindex="-1" aria-labelledby="duplicate-title">
            <strong id="duplicate-title">Возможная повторная запись</strong>
            <p role="alert">{{ stageTitle }} · {{ formatTime(workedOn) }}. По этому этапу уже есть запись.</p>
            <ul>
              <li v-for="entry in duplicate.conflicts" :key="entry.id">
                <b>Запись № {{ entry.id }} · Образцов — {{ entry.quantity }}</b>
                <div>Автор — {{ entry.actor }}</div>
                <div>Уже учтены — {{ entry.participants.join(', ') }}</div>
              </li>
            </ul>
            <p>Если это другая партия, отметьте её как дополнительную и добавьте пояснение. Рабочий день засчитается один раз.</p>
            <label>
              <input v-model="additional" type="checkbox" name="additional" :disabled="saving" />
              Это дополнительная работа
            </label>
          </section>
          <label class="field">{{ duplicate ? 'Пояснение к дополнительной работе' : 'Комментарий' }}
            <textarea v-model="comment" name="comment" :required="!!duplicate"
                      :placeholder="duplicate ? 'Укажите, какой объём добавляете и почему' : 'Необязательно'"
                      rows="2" maxlength="500" :disabled="saving" />
          </label>
        </template>
      </div>
      <footer>
        <p v-if="error && !loadFailed" class="error" role="alert">{{ error }}</p>
        <button type="button" :disabled="saving" @click="close">{{ duplicate ? 'Выйти без сохранения' : 'Отмена' }}</button>
        <button v-if="loadFailed" type="button" class="primary" @click="loadTeam">Повторить</button>
        <button v-else class="primary" type="submit" :disabled="!canSave">
          {{ saving ? 'Сохраняем…' : duplicate ? 'Добавить объём' : 'Сохранить запись' }}
        </button>
      </footer>
    </form>
  </dialog>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchApi, postApi, session } from '../../services/api'
import { stages, formatTime } from './stages'
import TeamPicker from './TeamPicker.vue'

const emit = defineEmits(['close', 'created'])
const dialog = ref(null)
const loading = ref(true)
const loadFailed = ref(false)
const saving = ref(false)
const error = ref('')
const stage = ref('')
const stageTitle = computed(() => stages.find(item => item.id === stage.value)?.title)
const quantity = ref('')
const workedOn = ref('')
const today = ref('')
const comment = ref('')
const actorParticipated = ref(true)
const users = ref([])
const laboratory = ref(null)
const teamIds = ref([])
const duplicate = ref(null)
const additional = ref(false)
const warning = ref(null)
const participantCount = computed(() => teamIds.value.length + Number(actorParticipated.value))
const canSave = computed(() =>
  !loading.value && !loadFailed.value && !saving.value && !!stage.value && !!workedOn.value && participantCount.value > 0 &&
  Number.isInteger(quantity.value) && quantity.value >= 1 && quantity.value <= 1000000 &&
  (!duplicate.value || (!!duplicate.value.token && additional.value && !!comment.value.trim()))
)

watch([stage, workedOn, quantity, actorParticipated, teamIds], () => {
  duplicate.value = null
  additional.value = false
  error.value = ''
}, { deep: true, flush: 'sync' })

async function loadTeam() {
  loading.value = true
  loadFailed.value = false
  error.value = ''
  try {
    const data = await fetchApi('/api/natcenter/team/')
    workedOn.value = today.value = data.today
    laboratory.value = data.laboratory
    users.value = data.laboratory ? data.users.filter(user => user.username !== session.value.username) : []
  } catch (e) {
    loadFailed.value = true
    error.value = e.message
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  dialog.value.showModal()
  return loadTeam()
})
onBeforeUnmount(() => dialog.value.close())

function close() {
  if (!saving.value) emit('close')
}

function requestId() {
  if (crypto.randomUUID) return crypto.randomUUID()
  // HTTP во внутренней сети может не предоставлять randomUUID.
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 15) | 64
  bytes[8] = (bytes[8] & 63) | 128
  return Array.from(bytes, (b, i) =>
    ([4, 6, 8, 10].includes(i) ? '-' : '') + b.toString(16).padStart(2, '0')).join('')
}

let lastRequest
async function save() {
  if (!canSave.value) return
  saving.value = true
  error.value = ''
  try {
    const payload = {
      stage: stage.value,
      quantity: quantity.value,
      worked_on: workedOn.value,
      comment: comment.value.trim(),
      actor_participated: actorParticipated.value,
      team_ids: [...teamIds.value].sort((a, b) => a - b)
    }
    if (duplicate.value) payload.additional_token = duplicate.value.token
    // Если ответ потерялся, повтор той же записи должен использовать прежний идентификатор.
    const key = JSON.stringify(payload)
    if (lastRequest?.key !== key) lastRequest = { key, id: requestId() }
    const result = await postApi('/api/natcenter/summary-work/', { ...payload, request_id: lastRequest.id })
    emit('created', result)
  } catch (e) {
    if (e.status === 409 && e.data?.code === 'already_recorded' && e.data.token) {
      duplicate.value = e.data
      additional.value = false
      lastRequest = null
      await nextTick()
      warning.value?.focus()
    } else {
      error.value = e.message
    }
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
@import './dialogs.css';
dialog[open], form { display: flex; flex-direction: column; }
dialog[open] { width: min(530px, calc(100vw - 24px)); max-height: min(92dvh, calc(100dvh - 24px)); }
form { min-height: 0; font-size: 14px; }
.body { overflow-y: auto; overscroll-behavior: contain; }
.hint { margin: 0 0 14px; color: #475569; }
.field { display: grid; gap: 5px; font-weight: 600; min-width: 0; }
.pair { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(185px, 100%), 1fr)); gap: 12px; margin-top: 12px; }
input:not([type=checkbox]), textarea, select {
  width: 100%; box-sizing: border-box; min-width: 0; padding: 9px 10px; border: 1px solid #bacbd4;
  border-radius: 8px; background: white; color: inherit; font: inherit; font-weight: 400; font-size: 16px;
}
textarea { resize: vertical; }
.warning { margin-bottom: 14px; padding: 14px; background: #fff7e6; border: 1px solid #e8c488; border-radius: 10px; color: #763808; }
.warning:focus { outline: 2px solid #b86f23; outline-offset: 2px; }
.warning ul { margin: 0; padding: 0; list-style: none; max-height: 165px; overflow-y: auto; }
.warning li { padding: 8px 0; border-top: 1px solid #e8c488; line-height: 1.5; }
.warning label { display: flex; align-items: center; gap: 8px; cursor: pointer; font-weight: 600; }
input[type=checkbox] { width: 17px; height: 17px; flex-shrink: 0; margin: 0; accent-color: #08695e; }
footer { border-top: 1px solid #e1e9ee; padding: 14px 20px; margin: 0; }
footer p { flex-basis: 100%; margin: 0; }
@media (max-width: 520px) {
  header, .body { padding: 14px; }
  footer { padding: 12px; gap: 8px; }
  footer button { padding: 10px 12px; }
}
</style>
