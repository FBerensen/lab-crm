<template>
  <section class="registry">
    <header>
      <h1>Протоколы по маркерам</h1>
      <button class="primary" :disabled="busy" @click="showForm = !showForm">
        {{ showForm ? 'Закрыть форму' : 'Добавить версию' }}
      </button>
    </header>
    <p>Для каждой культуры, маркера и направления руководитель выбирает одну апробированную версию. Предыдущая остаётся в архиве.</p>

    <form v-if="showForm" class="card" @submit.prevent="upload">
      <h3>Электронная копия</h3>
      <div class="fields">
        <label>Культура<input name="crop" required list="doc-crops" maxlength="100" placeholder="Например, горох" /></label>
        <datalist id="doc-crops"><option v-for="name in data.crops" :key="name" :value="name" /></datalist>
        <label>Маркер<input name="marker" required maxlength="80" /></label>
        <label>Направление
          <select name="kind" required>
            <option v-for="k in data.kinds" :key="k.value" :value="k.value">{{ k.label }}</option>
          </select>
        </label>
        <label>Версия<input name="version" required maxlength="40" /></label>
        <label>Название документа<input name="title" required maxlength="200" /></label>
        <label>Номер бумажного экземпляра<input name="paper_ref" maxlength="120" /></label>
        <label>Файл до 20 МБ<input type="file" name="file" accept=".xlsx,.docx,.pdf" required /></label>
      </div>
      <p>Файл XLSX, DOCX или PDF сохранится в папке автора без изменений. До подтверждения он доступен автору и руководителям.</p>
      <button class="primary" type="submit" :disabled="busy">Отправить на рассмотрение</button>
    </form>

    <div v-if="message" role="status" class="notice" :class="{ error: failed }">{{ message }}</div>
    <div class="card">
      <form class="filters" role="search" @submit.prevent="load(1)">
        <label>Культура
          <select v-model="crop" :disabled="busy" @change="load(1)">
            <option :value="null">Все культуры</option>
            <option v-for="name in data.crops" :key="name" :value="name">{{ name || 'Без культуры' }}</option>
          </select>
        </label>
        <label>Поиск по маркеру<input type="search" v-model.trim="marker" maxlength="80" /></label>
        <label>Направление
          <select v-model="kind" :disabled="busy" @change="load(1)">
            <option value="">Все направления</option>
            <option v-for="k in data.kinds" :key="k.value" :value="k.value">{{ k.label }}</option>
          </select>
        </label>
        <label>Статус
          <select v-model="state" :disabled="busy" @change="load(1)">
            <option value="">Все статусы</option>
            <option v-for="s in data.states" :key="s.value" :value="s.value">{{ s.label }}</option>
          </select>
        </label>
        <button class="primary" type="submit" :disabled="busy">Найти</button>
      </form>

      <p v-if="busy" role="status">Загрузка…</p>
      <p v-else-if="!data.total">По выбранным условиям документов нет.</p>
      <template v-else>
        <p>Документов — {{ data.total }}</p>
        <article v-for="doc in data.documents" :key="doc.id">
          <div class="description">
            <div class="tags">
              <strong>{{ doc.crop || 'Без культуры' }} · {{ doc.marker }}</strong>
              <span>{{ doc.kind }} · версия {{ doc.version }}</span>
              <span class="badge" :class="doc.state">{{ doc.state_label }}</span>
            </div>
            <h3>{{ doc.title }}</h3>
            <div>Добавил {{ doc.author }} · {{ date(doc.created_at) }}</div>
            <div v-if="doc.paper_ref">Бумажный экземпляр № {{ doc.paper_ref }}</div>
            <div v-if="doc.reviewer">Подтвердил {{ doc.reviewer }} · {{ date(doc.reviewed_at) }}</div>
            <a :href="doc.download" download>{{ doc.filename }} ↓</a>
          </div>
          <div v-if="data.can_review && doc.state !== 'archived'" class="actions">
            <button v-if="doc.state === 'draft'" class="primary" @click="review(doc, 'approve')">
              Подтвердить апробацию
            </button>
            <button class="archive" @click="review(doc, 'archive')">В архив</button>
          </div>
        </article>
        <nav v-if="data.pages > 1" aria-label="Страницы реестра">
          <button :disabled="data.page === 1" @click="load(data.page - 1)">Назад</button>
          {{ data.page }} из {{ data.pages }}
          <button :disabled="data.page >= data.pages" @click="load(data.page + 1)">Далее</button>
        </nav>
      </template>
    </div>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { fetchApi, postApi } from '../../services/api'

const data = ref({ kinds: [], states: [], documents: [] })
const showForm = ref(false)
const crop = ref(null)
const marker = ref('')
const state = ref('current')
const kind = ref('')
const busy = ref(false)
const failed = ref(false)
const message = ref('')
const date = value => new Date(value).toLocaleDateString('ru-RU')

async function load(page, notice = '') {
  busy.value = true
  failed.value = false
  message.value = notice
  const params = new URLSearchParams({ page, marker: marker.value, state: state.value, kind: kind.value })
  if (crop.value !== null) params.set('crop', crop.value)
  try {
    data.value = await fetchApi('/api/documents/?' + params)
  } catch (error) {
    failed.value = true
    message.value = error.message
  } finally {
    busy.value = false
  }
}

async function upload(event) {
  if (busy.value) return
  const form = new FormData(event.currentTarget)
  busy.value = true
  try {
    await postApi('/api/documents/', form)
    showForm.value = false
    crop.value = null
    marker.value = form.get('marker').trim()
    kind.value = form.get('kind')
    state.value = 'draft'
    await load(1, 'Копия сохранена и ожидает рассмотрения.')
  } catch (error) {
    failed.value = true
    message.value = error.message
  } finally {
    busy.value = false
  }
}

async function review(doc, action) {
  const approve = action === 'approve'
  const question = approve
    ? 'Подтвердить апробацию? Предыдущая действующая версия перейдёт в архив.'
    : 'Отправить документ в архив?'
  if (busy.value || !window.confirm(`${doc.marker} · ${doc.kind} · ${doc.version}\n${question}`)) return
  busy.value = true
  try {
    const result = await postApi('/api/documents/review/', { id: doc.id, action })
    state.value = result.state
    marker.value = doc.marker
    await load(1, approve ? 'Апробация подтверждена.' : 'Документ перенесён в архив.')
  } catch (error) {
    failed.value = true
    message.value = error.message
  } finally {
    busy.value = false
  }
}

onMounted(() => load(1))
</script>

<style scoped>
header, .filters, article, .tags, nav, .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
header, article { justify-content: space-between; }
header h1 { margin: 0; }
p, .description { font-size: 14px; color: #475569; line-height: 1.65; }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: 14px; }
label { display: grid; gap: 6px; min-width: 0; font-size: 13px; font-weight: 600; }
input, select, nav button, .archive { min-width: 0; box-sizing: border-box; border: 1px solid #bacbd4; border-radius: 6px; background: white; font: inherit; font-weight: 400; color: #102537; padding: 10px; }
input, select { width: 100%; height: 44px; }
button { font-size: 14px; cursor: pointer; }
.filters { align-items: end; }
.filters label { flex: 1 1 170px; }
article { padding: 20px 0; border-top: 1px solid #e1e9ee; overflow-wrap: anywhere; }
.description { flex: 1 1 320px; min-width: 0; }
.description h3 { margin: 8px 0 2px; color: #102537; }
.description a { display: inline-block; margin-top: 6px; color: #08695e; }
.tags strong { color: #102537; font-size: 16px; }
.badge { background: #e2e8f0; }
.current, .notice { background: #d9f6ec; color: #09574f; }
.draft { background: #fff3d2; color: #784b07; }
.notice { padding: 14px; border-radius: 8px; margin-bottom: 16px; }
.notice.error { color: #9f1239; background: #ffe4e6; }
</style>
