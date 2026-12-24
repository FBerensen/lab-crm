<template>
  <dialog ref="dialog" aria-labelledby="mark-title" @cancel.prevent="close">
    <header>
      <div>
        <h2 id="mark-title">{{ stage.title }}</h2>
        <small>{{ row.code }} · {{ row.crop }}</small>
        <div v-if="row.catalog_number" class="catalog">ВИР {{ row.catalog_number }} · {{ row.variety }}</div>
      </div>
      <button class="close" type="button" aria-label="Закрыть" :disabled="saving" @click="close">×</button>
    </header>
    <form class="body" @submit.prevent="save">
      <div v-if="mark.status !== 'pending'" class="previous">
        <strong>{{ statusLabels[mark.status] }}</strong> {{ valueText(mark.concentration) }}
        <p v-if="mark.comment">{{ mark.comment }}</p>
        <p v-if="mark.teammates?.length">Исполнители — {{ participants(mark).join(', ') }}</p>
        <small>{{ [mark.actor ? 'Записал(а) ' + mark.actor : '', formatTime(mark.at)].filter(Boolean).join(' · ') }}</small>
      </div>
      <p v-if="mark.legacy">Данные из журнала качества. Исправить их можно в исходной карточке.</p>
      <p v-else-if="locked(mark)">Изменить эту отметку может её автор. Руководитель может её снять.</p>
      <template v-else-if="!conflict">
        <fieldset class="results" :disabled="saving">
          <legend>{{ mark.status === 'failed' ? 'Новая попытка' : 'Результат' }}</legend>
          <label v-if="!mark.remove_only"><input v-model="status" type="radio" value="done" /> Выполнено</label>
          <label v-if="!mark.remove_only"><input v-model="status" type="radio" value="failed" /> Не удалось</label>
          <label v-if="mark.status !== 'pending' && mark.can_correct">
            <input v-model="status" type="radio" value="pending" /> Снять отметку
          </label>
        </fieldset>
        <template v-if="status === 'done'">
          <p v-if="!teamLoaded" role="status">Загружаем список исполнителей…</p>
          <p v-if="teamChanged" class="warning" role="alert">
            В прежнем составе есть сотрудники, которых больше нет в списке вашей лаборатории.
            Они исключены из новой отметки. Перепроверьте исполнителей перед сохранением.
          </p>
          <TeamPicker v-if="teamLoaded" v-model:active="group" v-model:own="own" v-model:ids="ids"
                      :users="users" :laboratory="laboratory" :disabled="saving" expandable />
        </template>
        <label v-if="stage.id === 'measurement' && status === 'done'" class="field">
          Концентрация, нг/мкл
          <input v-model.trim="value" type="text" inputmode="decimal" maxlength="12"
                 placeholder="Можно оставить пустым" :disabled="saving" />
        </label>
        <label class="field">Комментарий
          <textarea v-model.trim="comment" rows="3" maxlength="500" :disabled="saving" placeholder="Необязательно" />
        </label>
        <small>Запись будет внесена под логином {{ session.username }}.</small>
      </template>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <footer>
        <button type="button" :disabled="saving" @click="close">{{ conflict ? 'Обновить список' : 'Закрыть' }}</button>
        <button v-if="!locked(mark) && !conflict" class="primary" :disabled="!canSave" type="submit">
          {{ saving ? 'Сохраняем…' : 'Сохранить отметку' }}
        </button>
      </footer>
    </form>
  </dialog>
</template>

<script setup>
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { postApi, fetchApi, session } from '../../services/api'
import { statusLabels, valueText, formatTime, locked, participants } from './stages'
import TeamPicker from './TeamPicker.vue'

const props = defineProps({ row: Object, stage: Object })
const emit = defineEmits(['close', 'refresh'])
const dialog = ref(null)
const mark = props.row.marks[props.stage.id]
const status = ref(mark.remove_only ? 'pending' : 'done')
const group = ref(!!mark.team_ids?.length)
const own = ref(mark.actor_participated !== false)
const ids = ref([])
const users = ref([])
const laboratory = ref(null)
const teamLoaded = ref(false)
const teamChanged = ref(false)
const value = ref(mark.concentration ?? '')
const comment = ref(mark.status === 'done' && !mark.remove_only ? mark.comment : '')
const saving = ref(false)
const conflict = ref(false)
const error = ref('')
const canSave = computed(() => !saving.value && !conflict.value && !locked(mark) &&
  (status.value !== 'done' || (teamLoaded.value && (!group.value || own.value || ids.value.length > 0))))

onMounted(async () => {
  dialog.value.showModal()
  if (locked(mark) || mark.remove_only) return
  try {
    const data = await fetchApi('/api/natcenter/team/')
    laboratory.value = data.laboratory
    users.value = data.laboratory ? data.users.filter(user => user.username !== session.value.username) : []
    const eligible = new Set(users.value.map(user => user.id))
    const previous = mark.team_ids || []
    ids.value = previous.filter(id => eligible.has(id))
    teamChanged.value = ids.value.length !== previous.length
    teamLoaded.value = true
  } catch {
    // Общая панель приложения покажет ошибку.
  }
})
onBeforeUnmount(() => dialog.value.close())

function close() {
  if (!saving.value) emit(conflict.value ? 'refresh' : 'close')
}

async function save() {
  if (!canSave.value) return
  saving.value = true
  error.value = ''
  try {
    await postApi('/api/natcenter/stage/', {
      id: props.row.id, revision: props.row.revision, stage: props.stage.id,
      status: status.value, comment: comment.value, catalog_number: props.row.catalog_number,
      team_ids: group.value && status.value === 'done' ? ids.value : [],
      actor_participated: !group.value || status.value !== 'done' || own.value,
      concentration: status.value === 'done' && props.stage.id === 'measurement' ? value.value : null
    })
    emit('refresh', props.row.code + ' · ' + props.stage.title + ' — ' +
      (status.value === 'pending' ? 'отметка снята' : statusLabels[status.value].toLowerCase()))
  } catch (e) {
    error.value = e.message
    conflict.value = e.status === 409
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
@import './dialogs.css';
.previous { background: #eef4f7; border-radius: 8px; padding: 12px; margin-bottom: 16px; }
.previous small { display: block; margin-top: 4px; }
.results { padding: 0; margin: 0; border: none; display: flex; gap: 12px; flex-wrap: wrap; }
legend { font-weight: 600; margin-bottom: 10px; }
label { font-size: 14px; display: flex; gap: 6px; align-items: center; }
.catalog { margin-top: 6px; font-size: 14px; color: #08695e; }
.warning { margin-top: 16px; padding: 12px; background: #fff7e6; border-radius: 8px; color: #763808; font-size: 14px; }
input[type=checkbox], input[type=radio] { margin: 0; accent-color: #08695e; }
.field { display: grid; margin: 16px 0; font-weight: 600; }
textarea, input[type=text] {
  border-radius: 8px; padding: 10px; border: 1px solid #bacbd4; font-weight: 400;
  font-family: inherit; font-size: 16px; resize: vertical; min-width: 0;
}
</style>
