<template>
  <section class="photos" :aria-label="'Снимки геля №' + gel.id">
    <div class="top">
      <strong>Снимки · {{ gel.photos.length }} из {{ limits.photos }}</strong>
      <button v-if="gel.can_upload && gel.photos.length < limits.photos" type="button" class="outline"
              :aria-expanded="opened" :disabled="saving" @click="toggle">
        {{ opened ? 'Отмена' : '＋ Прикрепить фото' }}
      </button>
    </div>
    <div v-if="opened" class="panel">
      <p>Если у прибора нет доступа к сети, перенесите снимок на флешке и выберите его с компьютера, подключённого к CRM.</p>
      <form v-if="searchable" class="search" @submit.prevent="loadBlocks">
        <input v-model.trim="query" aria-label="Поиск блока" maxlength="100" placeholder="Код или название блока" />
        <button class="outline" :disabled="saving || loading">Найти блок</button>
      </form>
      <form @submit.prevent="save">
        <label>Исходный блок · по желанию
          <select v-model="selected" :disabled="saving || loading || !blocks.length">
            <option :value="null">{{ loading ? 'Загрузка…' : 'Только запись геля' }}</option>
            <option v-for="b in blocks" :key="b.id" :value="b">{{ b.label }} · версия {{ b.revision }}</option>
          </select>
        </label>
        <small v-if="!loading && !blockError">
          {{ blocks.length ? 'Показаны блоки с общими пробами.' : 'Блоки с общими пробами не найдены.' }}
          {{ more ? 'Показаны первые 25. Уточните поиск.' : '' }}
        </small>
        <div v-if="blockError" class="error" role="alert">
          {{ blockError }} <button class="outline" type="button" :disabled="saving" @click="loadBlocks">Обновить блоки</button>
        </div>
        <label>Фото · JPEG или PNG до {{ limits.bytes / 1048576 }} МБ и 16 Мп
          <input required type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" :disabled="saving" @change="pick" />
        </label>
        <button class="primary" :disabled="saving || !file || loading">{{ saving ? 'Сохраняем…' : 'Сохранить фото' }}</button>
      </form>
    </div>

    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <div v-for="photo in gel.photos" :key="photo.id" class="item">
      <div>
        <strong>{{ photo.block || 'Гель №' + gel.id }}</strong>
        <span v-if="photo.block"> · версия {{ photo.block_revision }}</span>
        <small>{{ photo.author }} · {{ new Date(photo.created_at).toLocaleString('ru-RU') }} · {{ size(photo.size) }}</small>
      </div>
      <div class="actions">
        <a :href="photo.url" target="_blank" rel="noopener" :aria-label="'Открыть снимок №' + photo.id">Открыть ↗</a>
        <a :href="photo.url + '?download=1'" :aria-label="'Скачать снимок №' + photo.id">Скачать</a>
      </div>
    </div>
  </section>
</template>

<script setup>
import { ref } from 'vue'
import { fetchApi, postApi } from '../../services/api'

const props = defineProps({ gel: Object, limits: Object })
const emit = defineEmits(['added'])
const endpoint = '/api/electrophoresis/' + props.gel.id + '/'
const opened = ref(false)
const saving = ref(false)
const loading = ref(false)
const blocks = ref([])
const more = ref(false)
const searchable = ref(false)
const query = ref('')
const selected = ref(null)
const file = ref(null)
const notice = ref('')
const error = ref('')
const blockError = ref('')
let request = 0

function size(bytes) {
  return bytes >= 1048576 ? (bytes / 1048576).toFixed(1) + ' МБ' : Math.ceil(bytes / 1024) + ' КБ'
}

function toggle() {
  opened.value = !opened.value
  notice.value = error.value = query.value = ''
  file.value = null
  searchable.value = false
  if (opened.value) loadBlocks()
}

async function loadBlocks() {
  const seq = ++request
  selected.value = null
  blockError.value = ''
  loading.value = true
  blocks.value = []
  try {
    const data = await fetchApi(endpoint + 'blocks/?q=' + encodeURIComponent(query.value), { silent: true })
    if (seq !== request) return
    blocks.value = data.rows
    more.value = data.more
    if (data.more) searchable.value = true
  } catch (e) {
    if (seq === request) blockError.value = e.message
  } finally {
    if (seq === request) loading.value = false
  }
}

function pick(event) {
  const item = event.target.files[0]
  file.value = null
  error.value = ''
  if (!item) return
  if (item.size > props.limits.bytes) error.value = 'Размер файла превышает ' + size(props.limits.bytes) + '.'
  else file.value = item
}

async function save() {
  if (!file.value || saving.value || loading.value) return
  saving.value = true
  error.value = ''
  const body = new FormData()
  body.append('file', file.value)
  if (selected.value) {
    body.append('block_id', selected.value.id)
    body.append('block_revision', selected.value.revision)
  }
  try {
    const data = await postApi(endpoint + 'photos/', body)
    if (!props.gel.photos.some(p => p.id === data.photo.id)) emit('added', data.photo)
    opened.value = false
    file.value = null
    notice.value = data.created ? 'Фото сохранено.' : 'Этот снимок уже есть в записи.'
  } catch (e) {
    error.value = e.message
    if (e.status === 409 && selected.value) blockError.value = 'Проверьте выбранный блок.'
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.photos { margin-top: 18px; font-size: 14px; overflow-wrap: anywhere; }
.top, .item, .search, .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.top, .item { justify-content: space-between; }
.item { border-top: 1px solid #dfe9ed; padding-top: 12px; margin-top: 12px; }
.panel { padding: 14px; margin-top: 10px; border-radius: 12px; background: #f3f8fa; }
p, small { color: #475569; line-height: 1.5; margin: 6px 0; }
small { display: block; font-size: 13px; }
label { display: grid; gap: 6px; margin: 12px 0 8px; font-weight: 600; }
input, select, .outline { padding: 10px; max-width: 100%; min-width: 0; box-sizing: border-box; border-radius: 9px; color: inherit; background: white; font: inherit; font-weight: 400; border: 1px solid #bdd1dd; }
button, a { cursor: pointer; }
a, .outline, p[role="status"] { color: #08695e; font-weight: 600; }
a { padding: 8px 0; text-underline-offset: 3px; }
button:disabled { opacity: .6; cursor: default; }
.search input { flex: 1 1 180px; }
.primary { margin-top: 4px; }
</style>
