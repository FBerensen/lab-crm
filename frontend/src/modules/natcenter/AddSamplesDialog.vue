<template>
  <dialog ref="dialog" :class="{ importing }" aria-labelledby="sample-title" @cancel.prevent="cancel">
    <form @submit.prevent="submit" :aria-busy="busy">
      <header>
        <h2 id="sample-title">{{ title }}</h2>
        <button type="button" class="close" aria-label="Закрыть" :disabled="saving" @click="cancel">×</button>
      </header>

      <div v-if="!importing" class="body fields">
        <div class="pair">
          <label>Код образца
            <input v-model="sample.code" name="code" maxlength="120" required autofocus :readonly="!!row" :disabled="saving" />
          </label>
          <label>Культура
            <input v-model="sample.crop" name="crop" maxlength="120" required :readonly="!!row" :disabled="busy" />
          </label>
        </div>
        <div class="lookup">
          <label>№ кат. ВИР
            <input v-model="sample.catalog_number" name="catalog_number" type="text" maxlength="80"
                   required :disabled="busy" aria-describedby="number-hint" @keydown.enter.prevent="lookup" />
          </label>
          <button type="button" class="secondary" :disabled="!canLookup" @click="lookup">
            {{ checking ? 'Сверяем…' : 'Сверить номер' }}
          </button>
          <small id="number-hint">Введите номер точно, включая нули в начале.</small>
        </div>
        <label>Сорт по справочнику ВИР
          <input name="variety" :value="variety" maxlength="200" readonly placeholder="Появится после сверки" />
          <small v-if="variety" class="verified" role="status">Номер подтверждён</small>
        </label>
        <label v-if="!row">Примечание <small>необязательно</small>
          <textarea v-model="sample.notes" name="notes" rows="3" maxlength="1000" :disabled="saving" />
          <small class="counter">{{ sample.notes.length }} / 1000</small>
        </label>
      </div>

      <div v-else class="body">
        <p v-if="catalog">В таблице нужны «№ кат. ВИР», «Культура» и «Сорт» или «Название».</p>
        <template v-else>
          <p>Укажите «Код образца», «Культура» и «№ кат. ВИР». Сорт подставится из справочника.
            Если сорт уже указан, проверим совпадение.</p>
          <a href="/api/natcenter/template/" download>Скачать шаблон XLSX</a>
        </template>
        <div class="pair import-fields">
          <label>Общая культура <small>если её нет в файле</small>
            <input v-model="sample.crop" name="crop" maxlength="120" :disabled="busy" />
          </label>
          <label v-if="sheets.length">Лист таблицы
            <select v-model="sheet" name="sheet" required :disabled="busy" @change="checkFile">
              <option value="" disabled>Выберите лист</option>
              <option v-for="name in sheets" :key="name" :value="name">{{ name }}</option>
            </select>
          </label>
        </div>
        <div class="picker">
          <label class="choose">
            {{ file ? 'Заменить файл' : 'Выбрать файл' }}
            <input type="file" name="file" :accept="catalog ? '.docx,.xlsx,.csv' : '.xlsx,.csv'" :disabled="busy"
                   aria-describedby="file-hint" @change="selectFile" />
          </label>
          <div>
            <strong v-if="file">{{ file.name }}</strong>
            <small id="file-hint">{{ formats }} · до 5 МБ и 1000 строк</small>
          </div>
        </div>

        <p v-if="checking" role="status">Проверяем файл…</p>
        <template v-if="preview">
          <div role="status" class="summary" :class="{ invalid: preview.invalid > 0 }">
            <strong>Всего строк — {{ preview.total }} · Без ошибок — {{ preview.valid }} · С ошибками — {{ preview.invalid }}</strong>
            <p v-if="preview.invalid">Ошибки показаны первыми. Исправьте файл и выберите его заново
              <template v-if="preview.valid">или подтвердите пропуск строк с ошибками</template>.</p>
            <p v-else-if="!preview.total">Добавьте строки в файл и повторите проверку.</p>
            <p v-else>Проверьте данные перед сохранением.</p>
          </div>

          <div v-if="preview.total" class="rows" tabindex="0" role="region" aria-label="Предпросмотр файла">
            <table>
              <thead>
                <tr>
                  <th>Строка</th>
                  <th v-if="!catalog">Код образца</th>
                  <th>Культура</th>
                  <th>№ кат. ВИР</th>
                  <th>Сорт</th>
                  <th v-if="preview.invalid">Проверка</th>
                  <th v-else-if="!catalog">Примечание</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in orderedRows" :key="row.row" :class="{ invalid: row.error }">
                  <td>{{ row.row }}</td>
                  <td v-if="!catalog">{{ row.code || '—' }}</td>
                  <td>{{ row.crop || '—' }}</td>
                  <td>{{ row.catalog_number || '—' }}</td>
                  <td>{{ row.variety || '—' }}</td>
                  <td v-if="preview.invalid">{{ row.error || 'Без ошибок' }}</td>
                  <td v-else-if="!catalog">{{ row.notes || '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </div>

      <footer>
        <p v-if="error" role="alert" class="invalid">{{ error }}</p>
        <label v-if="preview?.invalid && preview.valid" class="confirmation">
          <input v-model="skipInvalid" type="checkbox" name="skip_invalid" :disabled="saving" />
          Загрузить только проверенные строки
        </label>
        <button type="button" class="secondary" :disabled="saving" @click="cancel">Отмена</button>
        <button v-if="importing && file && !preview" type="button" class="primary"
                :disabled="busy || (sheets.length > 0 && !sheet)" @click="checkFile">
          {{ checking ? 'Проверяем…' : 'Проверить снова' }}
        </button>
        <button v-else type="submit" class="primary" :disabled="!canSave">
          {{ saving ? 'Сохраняем…' : saveLabel }}
        </button>
      </footer>
    </form>
  </dialog>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { postApi } from '../../services/api'

const props = defineProps({ mode: { type: String, required: true }, row: Object })
const emit = defineEmits(['close', 'created'])
const importing = computed(() => ['import', 'catalog'].includes(props.mode))
const catalog = computed(() => props.mode === 'catalog')
const title = computed(() => ({
  verify: 'Сверка старой записи', manual: 'Новый образец', import: 'Импорт образцов', catalog: 'Импорт справочника ВИР'
})[props.mode])
const saveLabel = computed(() => ({
  verify: 'Подтвердить привязку', manual: 'Добавить образец', import: 'Сохранить список', catalog: 'Обновить справочник'
})[props.mode])
const formats = computed(() => catalog.value ? 'DOCX, XLSX или CSV' : 'XLSX или CSV')
const dialog = ref(null)
const sample = reactive({ code: props.row?.code || '', crop: props.row?.crop || '', catalog_number: '', notes: '' })
const variety = ref('')
const file = shallowRef(null)
const sheets = ref([])
const sheet = ref('')
const preview = shallowRef(null)
const skipInvalid = ref(false)
const checking = ref(false)
const saving = ref(false)
const error = ref('')
const busy = computed(() => checking.value || saving.value)
const canLookup = computed(() => !busy.value && !!sample.crop.trim() && !!sample.catalog_number.trim())
const canSave = computed(() => {
  if (busy.value) return false
  if (!importing.value) return canLookup.value && !!sample.code.trim() && !!variety.value
  const data = preview.value
  return !!data?.token && data.valid > 0 && (data.invalid === 0 || skipInvalid.value)
})
const orderedRows = computed(() => {
  const { rows, invalid } = preview.value
  return invalid ? [...rows.filter(row => row.error), ...rows.filter(row => !row.error)] : rows
})

onMounted(() => dialog.value.showModal())
onBeforeUnmount(() => dialog.value.close())

function resetCheck() {
  preview.value = null
  skipInvalid.value = false
  variety.value = ''
  error.value = ''
}

watch([() => sample.crop, () => sample.catalog_number, sheet], resetCheck, { flush: 'sync' })

function cancel() {
  if (!saving.value) emit('close')
}

async function lookup() {
  if (!canLookup.value) return
  resetCheck()
  checking.value = true
  try {
    const data = await postApi('/api/natcenter/lookup/', {
      crop: sample.crop.trim(), catalog_number: sample.catalog_number.trim()
    })
    variety.value = data.variety
  } catch (e) {
    error.value = e.message
  } finally {
    checking.value = false
  }
}

function selectFile(event) {
  const selected = event.target.files[0]
  event.target.value = '' // Позволяет повторно выбрать исправленный файл с тем же именем.
  if (!selected) return
  resetCheck()
  file.value = null
  sheets.value = []
  sheet.value = ''
  const allowed = catalog.value ? /\.(xlsx|csv|docx)$/i : /\.(xlsx|csv)$/i
  if (!allowed.test(selected.name)) {
    error.value = 'Выберите файл в формате ' + formats.value + '.'
  } else if (!selected.size || selected.size > 5 * 1024 * 1024) {
    error.value = selected.size ? 'Файл превышает 5 МБ.' : 'Файл пуст.'
  } else {
    file.value = selected
    checkFile()
  }
}

function upload(action) {
  const body = new FormData()
  body.append('file', file.value)
  body.append('action', action)
  body.append('kind', catalog.value ? 'catalog' : 'samples')
  body.append('crop', sample.crop.trim())
  body.append('sheet', sheet.value)
  if (action === 'commit') {
    body.append('token', preview.value.token)
    if (preview.value.invalid && skipInvalid.value) body.append('skip_invalid', '1')
  }
  return postApi('/api/natcenter/import/', body)
}

async function checkFile() {
  if (busy.value || !file.value || (sheets.value.length && !sheet.value)) return
  resetCheck()
  checking.value = true
  try {
    const data = await upload('preview')
    if (data.sheets?.length && !data.rows) {
      sheets.value = data.sheets
      sheet.value = ''
    } else {
      preview.value = data
      if (data.valid && !data.token) error.value = 'Не удалось подтвердить проверку. Выберите файл заново.'
    }
  } catch (e) {
    error.value = e.message
  } finally {
    checking.value = false
  }
}

async function submit() {
  if (!canSave.value) return
  saving.value = true
  error.value = ''
  try {
    const result = importing.value
      ? await upload('commit')
      : await postApi(props.row ? '/api/natcenter/verify/' : '/api/natcenter/samples/', {
        id: props.row?.id, revision: props.row?.revision,
        code: sample.code.trim(), crop: sample.crop.trim(), catalog_number: sample.catalog_number.trim(),
        variety: variety.value, notes: sample.notes.trim()
      })
    emit('created', result)
  } catch (e) {
    resetCheck()
    error.value = e.message
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
dialog {
  --space: clamp(16px, 3vw, 26px);
  width: min(510px, calc(100% - 24px)); max-width: none; max-height: none;
  padding: 0; border: 0; border-radius: 16px; color: #102537; background: white;
  box-shadow: 0 20px 70px #10253736; font-size: 14px; line-height: 1.5;
}
dialog.importing { width: min(830px, calc(100% - 24px)); }
dialog::backdrop { background: #10253785; }
form { display: flex; flex-direction: column; max-height: calc(100dvh - 24px); }
header, footer, .picker { display: flex; align-items: center; gap: 12px; }
header { justify-content: space-between; padding: 16px var(--space) 0; }
h2 { margin: 0; font-size: 21px; letter-spacing: -.4px; }
button { cursor: pointer; color: inherit; background: none; border: 0; font: inherit; }
button:disabled, .choose:has(:disabled) { opacity: .6; cursor: default; }
.close { width: 36px; height: 36px; font-size: 26px; line-height: 1; border-radius: 8px; }
.close:hover, .secondary:hover { background: #edf4f6; }
.body { padding: 16px var(--space) 20px; overflow-y: auto; overscroll-behavior: contain; }
.fields { display: grid; gap: 12px; }
.pair, .lookup { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(190px, 100%), 1fr)); gap: 12px; align-items: end; }
.import-fields { margin-top: 16px; }
.lookup { grid-template-columns: minmax(0, 1fr) auto; row-gap: 0; }
.lookup button { margin-bottom: 3px; height: 44px; color: #08695e; }
.lookup small { grid-column: 1 / -1; }
label { min-width: 0; font-weight: 600; }
small { font-size: 13px; font-weight: 400; color: #526576; }
.verified { color: #08695e; }
.counter { display: block; text-align: right; }
input:not([type=file], [type=checkbox]), textarea, select {
  display: block; width: 100%; min-width: 0; box-sizing: border-box; margin: 5px 0 3px;
  font: inherit; font-size: 16px; font-weight: 400; color: inherit; background: white; border: 1px solid #bacbd4;
  border-radius: 8px; padding: 9px 11px; resize: vertical;
}
input[readonly]:not([type=file]) { background: #f5f8fa; }
select { height: 44px; }
:focus-visible, .choose:focus-within { outline: 2px solid #08695e; outline-offset: 2px; }
p { margin: 0; }
a { display: inline-block; margin-top: 8px; color: #08695e; font-weight: 600; text-underline-offset: 3px; }
.picker { flex-wrap: wrap; margin: 16px 0; background: #f5f8fa; border: 1px dashed #bacbd4; border-radius: 10px; padding: 14px; }
.picker div { flex: 1 1 195px; min-width: 0; overflow-wrap: anywhere; }
.picker small { display: block; }
.choose, .secondary { padding: 10px 14px; border: 1px solid #bacbd4; border-radius: 8px; background: white; }
.choose { position: relative; color: #08695e; }
.choose input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
.summary, [role=alert] { padding: 10px 14px; background: #e6f6f1; color: #09574f; border-radius: 8px; }
.invalid { background: #fff1f2; color: #9f1239; }
.rows { margin-top: 12px; max-height: 34dvh; overflow: auto; border: 1px solid #e1e9ee; border-radius: 8px; }
table { table-layout: fixed; min-width: 600px; }
th, td { padding: 8px; vertical-align: top; overflow-wrap: anywhere; font-size: 13px; }
th { position: sticky; top: 0; }
th:first-child { width: 52px; }
th:last-child { width: 26%; }
footer { flex-wrap: wrap; justify-content: flex-end; border-top: 1px solid #e1e9ee; padding: 16px var(--space); }
footer p { flex: 1 0 100%; box-sizing: border-box; overflow-wrap: anywhere; max-height: 20dvh; overflow: auto; }
.confirmation { margin-right: auto; display: flex; align-items: center; gap: 8px; cursor: pointer; }
.confirmation input { flex-shrink: 0; width: 18px; height: 18px; margin: 0; accent-color: #08695e; }
@media (max-width: 520px) {
  .confirmation { flex-basis: 100%; }
  footer { gap: 8px; }
  footer button { padding: 10px 12px; }
}
</style>
