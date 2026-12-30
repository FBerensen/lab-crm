<template>
  <section class="picker card">
    <header>
      <strong>Апробированные протоколы</strong>
      <router-link to="/documents">Справочник по маркерам ↗</router-link>
    </header>
    <div v-if="crops.length" class="fields">
      <label>Культура
        <select v-model="crop" @change="loadMarkers">
          <option :value="null">Выберите культуру</option>
          <option v-for="name in crops" :key="name" :value="name">{{ name || 'Без культуры' }}</option>
        </select>
      </label>
      <label>Маркер
        <select v-model="marker" :disabled="!markers.length" @change="loadDocument">
          <option value="">Выберите маркер</option>
          <option v-for="name in markers" :key="name" :value="name">{{ name }}</option>
        </select>
      </label>
      <div class="summary">
        <b>Условия · утверждённая версия</b>
        <a v-if="document" :href="document.download" download>{{ document.title }} · {{ document.version }} ↓</a>
        <span v-else>После выбора маркера здесь появится документ.</span>
        <span v-if="document?.paper_ref">Бумажный экземпляр № {{ document.paper_ref }}</span>
      </div>
    </div>
    <p v-if="error" role="alert">{{ error }} <button type="button" @click="loadCrops">Обновить</button></p>
    <p v-else-if="busy" role="status">Загружаем справочник…</p>
    <p v-else-if="!crops.length">Пока нет утверждённых версий. Бланк можно заполнить без ссылки на документ.</p>
    <p v-else-if="document">В бланке сохранится ссылка на эту версию. Поля бланка заполняются отдельно.</p>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { fetchApi } from '../../services/api'

const props = defineProps({ kind: { type: String, required: true } })
const document = defineModel()
const crops = ref([])
const markers = ref([])
const crop = ref(null)
const marker = ref('')
const error = ref('')
const busy = ref(false)
let counter = 0

async function request(fields, apply) {
  const turn = ++counter
  document.value = null
  busy.value = true
  error.value = ''
  try {
    const params = new URLSearchParams({ catalogue: 1, kind: props.kind, ...fields })
    const data = await fetchApi('/api/documents/?' + params, { silent: true })
    if (turn === counter) apply(data)
  } catch (e) {
    if (turn === counter) error.value = e.message
  } finally {
    if (turn === counter) busy.value = false
  }
}

function loadCrops() {
  crop.value = null
  marker.value = ''
  markers.value = []
  request({}, data => { crops.value = data.crops })
}
function loadMarkers() {
  marker.value = ''
  markers.value = []
  if (crop.value === null) return loadCrops()
  request({ crop: crop.value }, data => { markers.value = data.markers })
}
function loadDocument() {
  if (!marker.value) return loadMarkers()
  request({ crop: crop.value, marker: marker.value }, data => {
    document.value = data.document
    if (!data.document) error.value = 'Версия больше недоступна.'
  })
}
onMounted(loadCrops)
</script>

<style scoped>
.picker { padding:18px 20px; margin-bottom:14px; }
header { display:flex; flex-wrap:wrap; gap:8px; justify-content:space-between; }
.fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr)); gap:16px; margin-top:14px; }
label, .summary { display:grid; align-content:start; gap:6px; min-width:0; font-size:14px; overflow-wrap:anywhere; }
select { padding:10px; min-width:0; border-radius:8px; background:white; border:1px solid #bcced8; color:inherit; font:inherit; }
a { color:#006d65; font-size:14px; }
p, span { margin:0; color:#526478; font-size:13px; line-height:1.55; }
p { margin-top:10px; }
</style>
