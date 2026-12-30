<template>
  <section class="library">
    <header>
      <h1>База знаний</h1>
      <a class="primary" :href="adminPath + 'add/'">Добавить материал</a>
    </header>
    <p class="intro">В подсказках по разделам видны только материалы, которые проверил руководитель.
      Аннотации из <a href="https://apgena.ru/rubrics/baza/" target="_blank" rel="noopener noreferrer">базы APGENA</a>
      доступны без интернета. Для чтения первоисточника нужно подключение.</p>

    <p v-if="loading" role="status">Загружаем материалы…</p>
    <p v-else-if="!articles.length" class="card">Пока нет доступных материалов. Здесь появятся ваши черновики и проверенные публикации.</p>
    <template v-else>
      <div class="filters card" role="search" aria-label="Поиск по базе знаний">
        <label>
          Поиск
          <input v-model.trim="search" type="search" placeholder="Название, текст или автор" />
        </label>
        <label>
          Категория
          <select v-model="category">
            <option value="">Все категории</option>
            <option v-for="[key, label] in categories" :key="key" :value="key">{{ label }}</option>
          </select>
        </label>
        <label>
          Формат
          <select v-model="kind">
            <option value="">Все форматы</option>
            <option v-for="[key, label] in kinds" :key="key" :value="key">{{ label }}</option>
          </select>
        </label>
        <label>
          Статус
          <select v-model="status">
            <option value="">Все статусы</option>
            <option value="verified">Проверенные</option>
            <option value="pending">Без проверки</option>
            <option value="external">Внешние источники</option>
          </select>
        </label>
      </div>

      <div class="result-bar">
        <span role="status">Найдено {{ results.length }} из {{ articles.length }}</span>
        <button v-if="search || category || kind || status" type="button" @click="reset">Сбросить фильтры</button>
      </div>
      <p v-if="!results.length" class="card">Материалы не найдены. Измените запрос или снимите фильтры.</p>
      <div class="article-grid">
        <article class="card" v-for="article in results" :key="article.id">
          <div class="meta">
            <span>{{ article.category_label }} · {{ article.kind_label }}</span>
            <span class="badge" :class="{ verified: article.is_verified }">
              {{ article.external ? 'Внешний источник' : article.is_verified ? 'Проверено' : 'Без проверки' }}
            </span>
          </div>
          <h2>{{ article.title }}</h2>
          <p>{{ article.summary }}</p>
          <details>
            <summary>{{ article.external ? 'Аннотация и источник' : 'Полный текст' }}</summary>
            <p class="full-text">{{ article.content }}</p>
            <a v-if="article.link" :href="article.link.href" target="_blank" rel="noopener noreferrer"
               referrerpolicy="no-referrer">{{ article.external ? 'Читать на' : 'Открыть иллюстрацию на' }} {{ article.link.hostname }} ↗</a>
          </details>
          <footer>
            <span>{{ article.external ? 'Источник' : 'Автор' }} · {{ article.author }}</span>
            <span v-if="article.is_verified">
              Проверил {{ article.verified_by }} · {{ date.format(new Date(article.verified_at)) }}
            </span>
            <a v-if="!article.external" :href="adminPath + article.id + '/change/'">Карточка материала</a>
          </footer>
        </article>
      </div>
    </template>
  </section>
</template>

<script setup>
import { references } from './references'
import { ref, computed, onMounted } from 'vue'
import { fetchApi, session } from '../../services/api'

const adminPath = computed(() => session.value.admin_url + 'lab/knowledgearticle/')
const articles = ref(references)
const search = ref('')
const category = ref('')
const kind = ref('')
const status = ref('')
const loading = ref(true)
const date = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium' })

function options(field) {
  const values = articles.value.map(item => [item[field], item[field + '_label']])
  return [...new Map(values)].sort((a, b) => a[1].localeCompare(b[1], 'ru'))
}
const categories = computed(() => options('category'))
const kinds = computed(() => options('kind'))

const results = computed(() => {
  const query = search.value.toLowerCase()
  return articles.value.filter(item => {
    if (category.value && item.category !== category.value) return false
    if (kind.value && item.kind !== kind.value) return false
    const state = item.external ? 'external' : item.is_verified ? 'verified' : 'pending'
    if (status.value && state !== status.value) return false
    return !query || [item.title, item.summary, item.content, item.author, item.category_label]
      .some(text => text.toLowerCase().includes(query))
  })
})

function reset() {
  search.value = category.value = kind.value = status.value = ''
}

function illustrationLink(value) {
  if (!value) return null
  try {
    const url = new URL(value)
    return url.protocol === 'https:' && !url.username && !url.password ? url : null
  } catch {
    return null
  }
}

onMounted(async () => {
  try {
    const { articles: items } = await fetchApi('/api/knowledge/')
    articles.value = items.map(item => ({ ...item, link: illustrationLink(item.infographic_url) })).concat(references)
  } catch {
    // App.vue displays the shared API error and retry action.
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.library { max-width: 1340px; }
header, .result-bar, .meta { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }
.library h1 { margin: 0; }
.intro { margin: 12px 0 24px; color: #475569; }
.filters { display: grid; grid-template-columns: 2fr 1.4fr 1.2fr 1fr; gap: 14px; }
label { min-width: 0; display: grid; gap: 6px; font-size: 13px; font-weight: 600; color: #334155; }
input, select {
  box-sizing: border-box; width: 100%; min-width: 0; height: 40px; padding: 8px 10px;
  background: #fff; border: 1px solid #b9c9d4; border-radius: 7px; color: #102537; font-size: 14px;
}
.result-bar { min-height: 28px; margin-bottom: 12px; color: #475569; font-size: 14px; }
button, article a, summary { color: #08695e; cursor: pointer; font-weight: 600; }
button { border: 0; padding: 4px; background: transparent; font-size: inherit; text-decoration: underline; }
.article-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(345px, 100%), 1fr)); gap: 16px; }
article { display: flex; flex-direction: column; margin: 0; overflow-wrap: anywhere; font-size: 14px; line-height: 1.55; }
.meta, footer { font-size: 13px; color: #475569; }
.badge { color: #8a4307; background: #fff2d6; }
.verified { color: #06594f; background: #dcf8ef; }
h2 { font-size: 19px; line-height: 1.3; margin: 16px 0 0; }
article p { margin: 8px 0 14px; color: #334155; }
.full-text { white-space: pre-wrap; }
details { margin-bottom: 18px; }
footer { margin-top: auto; padding-top: 12px; border-top: 1px solid #e1e9ee; display: grid; gap: 5px; }
@media (max-width: 1130px) { .filters { grid-template-columns: 1fr 1fr; } }
@media (max-width: 540px) { .filters { grid-template-columns: 1fr; } }
</style>
