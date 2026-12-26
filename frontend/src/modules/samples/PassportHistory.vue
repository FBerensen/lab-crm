<template>
  <section class="p-history" :aria-busy="loading">
    <div class="p-row"><h3>История образца</h3><button class="p-btn" :disabled="loading" @click="load(1)">Обновить</button></div>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <p v-else-if="loading" role="status">Загружаем историю…</p>
    <template v-else-if="data">
      <p class="p-muted" v-if="!data.total">Записей пока нет.</p>
      <ol v-else>
        <li v-for="item in data.rows" :key="item.source + item.id">
          <small>{{ formatTime(item.at) }} · {{ names[item.source] }}</small>
          <strong>{{ item.title }}</strong>
          <span v-if="item.past" class="p-badge">Прежняя отметка</span>
          <span v-if="item.correction"> · Исправление записи №{{ item.correction }}</span>
          <p v-if="item.message">{{ item.message }}</p>
          <small v-if="item.people?.length">Исполнители · {{ item.people.join(', ') }}</small>
          <small>{{ [item.actor && 'Внёс ' + item.actor, item.day && 'Дата работы ' + formatTime(item.day)].filter(Boolean).join(' · ') }}</small>
        </li>
      </ol>
      <PassportPager :data="data" @page="load" />
    </template>
  </section>
</template>
<script setup>
import { onMounted, ref, shallowRef } from 'vue'
import { fetchApi } from '../../services/api'
import { formatTime } from '../natcenter/stages'
import PassportPager from './PassportPager.vue'
const props = defineProps({ sampleId: Number })
const data = shallowRef(null)
const loading = ref(false)
const error = ref('')
const names = { passport: 'Паспорт', log: 'Журнал работ', center: 'Наццентр', batch: 'Наццентр', storage: 'Хранение',
  record: 'Заключения', decision: 'Решение руководителя' }
async function load(page) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    data.value = await fetchApi('/api/passports/sample/' + props.sampleId + '/history/?page=' + page, {silent:true})
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
onMounted(() => load(1))
</script>
