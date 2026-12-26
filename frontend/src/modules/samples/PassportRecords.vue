<template>
  <section class="records" aria-label="Заключения по образцу" :aria-busy="busy">
    <header>
      <h3>Заключения и файлы</h3>
      <button v-if="data && !writing" type="button" class="primary" :disabled="busy" @click="begin">
        Добавить заключение
      </button>
    </header>
    <p v-if="error" class="error" role="alert">
      {{ error }}
      <button v-if="!writing" type="button" :disabled="busy" @click="load()">Обновить список</button>
    </p>
    <p v-else-if="notice" role="status" class="notice">{{ notice }}</p>
    <p v-else-if="busy && !data" role="status">Загружаем заключения…</p>

    <form v-if="writing" class="entry" @submit.prevent="submit">
      <label>Текст заключения
        <textarea v-model="text" name="text" maxlength="4000" rows="4" required :disabled="busy"></textarea>
      </label>
      <label>Файл по желанию · PDF, PNG или JPEG до 20 МБ
        <input type="file" name="file" accept=".pdf,.png,.jpg,.jpeg" :disabled="busy" />
      </label>
      <p>До утверждения заключение и файл видны только автору и руководителям.</p>
      <div class="actions">
        <button class="primary" :disabled="busy || !text.trim()">Отправить на рассмотрение</button>
        <button type="button" :disabled="busy" @click="cancel">Отмена</button>
      </div>
    </form>

    <template v-if="data">
      <p v-if="!data.current">Для этого образца пока нет утверждённого заключения.</p>
      <template v-for="(record, i) in entries" :key="record.id">
        <h4 v-if="i === (data.current ? 1 : 0)">История и рассмотрение · {{ data.total }}</h4>
        <article :class="record.state">
          <div class="meta">
            <span class="badge">{{ record.state_label }}</span>
            <span>№ {{ record.id }} · {{ record.author }} · {{ formatTime(record.created_at) }}</span>
          </div>
          <p class="text">{{ record.text }}</p>
          <a v-if="record.download" :href="record.download" download>{{ record.filename }} ↓</a>
          <p v-if="record.reviewer">Рассмотрел(а) {{ record.reviewer }} · {{ formatTime(record.reviewed_at) }}</p>
          <p v-if="record.comment" class="text">{{ record.comment }}</p>
          <template v-if="record.state === 'pending' && data.can_review && !writing">
            <form v-if="decision?.id === record.id" @submit.prevent="review">
              <label v-if="decision.action === 'return'">Причина возврата
                <textarea v-model="reason" required rows="2" maxlength="500" :disabled="busy"></textarea>
              </label>
              <p v-else-if="data.current">Заключение № {{ data.current.id }} перейдёт в архив.</p>
              <p v-else>Утверждённое заключение будет доступно сотрудникам с доступом к паспорту.</p>
              <div class="actions">
                <button class="primary" :disabled="busy || (decision.action === 'return' && !reason.trim())">
                  {{ decision.action === 'return' ? 'Вернуть автору' : 'Подтвердить утверждение' }}
                </button>
                <button type="button" :disabled="busy" @click="cancel">Отмена</button>
              </div>
            </form>
            <div v-else class="actions">
              <button type="button" class="primary" :disabled="busy" @click="choose(record.id, 'approve')">Утвердить</button>
              <button type="button" :disabled="busy" @click="choose(record.id, 'return')">Вернуть</button>
            </div>
          </template>
        </article>
      </template>
      <footer v-if="data.pages > 1">
        <button type="button" :disabled="busy || data.page === 1" @click="load(data.page - 1)">Назад</button>
        {{ data.page }} из {{ data.pages }}
        <button type="button" :disabled="busy || data.page >= data.pages" @click="load(data.page + 1)">Далее</button>
      </footer>
    </template>
  </section>
</template>

<script setup>
import { computed, ref, shallowRef, watch } from 'vue'
import { fetchApi, postApi } from '../../services/api'
import { formatTime } from '../natcenter/stages'

const props = defineProps({ sampleId: { type: Number, required: true } })
const emit = defineEmits(['changed'])
const url = computed(() => '/api/passports/sample/' + props.sampleId + '/records/')
const data = shallowRef(null)
const entries = computed(() => data.value.current ? [data.value.current, ...data.value.rows] : data.value.rows)
const busy = ref(false)
const writing = ref(false)
const text = ref('')
const reason = ref('')
const decision = ref(null)
const notice = ref('')
const error = ref('')
let revision = 0

function cancel() {
  writing.value = false
  decision.value = null
  reason.value = text.value = notice.value = error.value = ''
}

function begin() {
  cancel()
  writing.value = true
}

function choose(id, action) {
  cancel()
  decision.value = { id, action }
}

async function load(page = 1, message = '') {
  const request = ++revision
  busy.value = true
  decision.value = null
  error.value = ''
  notice.value = message
  try {
    const result = await fetchApi(url.value + '?page=' + page, { silent: true })
    if (request === revision) data.value = result
  } catch (e) {
    if (request === revision) error.value = e.message
  } finally {
    if (request === revision) busy.value = false
  }
}

async function save(suffix, body, message) {
  if (busy.value) return
  const request = ++revision
  busy.value = true
  error.value = ''
  try {
    await postApi(url.value + suffix, body)
    if (request !== revision) return
    cancel()
    emit('changed')
    await load(1, message)
  } catch (e) {
    if (request === revision) error.value = e.message
  } finally {
    if (request === revision) busy.value = false
  }
}

function submit(event) {
  const body = new FormData(event.currentTarget)
  if (body.get('file')?.size > 20 * 1024 * 1024) {
    error.value = 'Размер файла не должен превышать 20 МБ.'
    return
  }
  save('', body, 'Заключение передано на рассмотрение.')
}

function review() {
  const body = { ...decision.value, current: data.value.current?.id ?? null, comment: reason.value }
  save('review/', body, body.action === 'approve' ? 'Заключение утверждено.' : 'Заключение возвращено автору.')
}

watch(() => props.sampleId, () => {
  cancel()
  data.value = null
  load()
}, { immediate: true })
</script>

<style scoped>
.records { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; font-size: 14px; overflow-wrap: anywhere; }
header, footer, .meta, .actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
header { justify-content: space-between; }
footer { justify-content: flex-end; }
h3, h4, p { margin: 0; }
h3 { font-size: 17px; }
h4 { margin-top: 6px; }
p, .meta { font-size: 13px; color: #526576; line-height: 1.5; }
.text { white-space: pre-wrap; color: #12263c; font-size: 14px; }
article, form, label { display: grid; grid-template-columns: minmax(0, 1fr); gap: 9px; }
article, .entry { padding: 14px; border: 1px solid #dfe7ef; border-radius: 12px; background: white; }
.entry { background: #f5f8fc; }
article.current { background: #edfaf6; border-color: #b7e5d9; }
.badge { padding: 3px 9px; background: #ecf1f7; }
.current .badge { background: #d3f2ea; color: #08695e; }
.pending .badge { background: #e7eefb; color: #2256aa; }
.returned .badge { background: #fff3e4; color: #984504; }
label { font-weight: 600; font-size: 13px; gap: 6px; }
textarea, input { width: 100%; min-width: 0; box-sizing: border-box; font: inherit; font-weight: 400; }
textarea { resize: vertical; font-size: 14px; padding: 10px; border: 1px solid #bacbd4; border-radius: 8px; }
button { padding: 9px 13px; font: inherit; font-weight: 600; font-size: 13px; border-radius: 8px; cursor: pointer; }
button:not(.primary) { background: white; color: #354c64; border: 1px solid #bacbd4; }
button:disabled { opacity: .6; cursor: default; }
a, .notice { color: #08695e; }
a { justify-self: start; text-underline-offset: 3px; }
.error { color: #9f1239; }
@media print { button, form { display: none; } }
</style>
