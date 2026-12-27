<template>
  <section class="card" role="status">
    <h1>Этикетка МКР</h1>
    <p v-if="error" class="error">{{ error }}</p>
    <p v-else>Открываем паспорт образца…</p>
    <router-link v-if="error" to="/microplants">К реестру образцов</router-link>
  </section>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchApi } from '../../services/api'
import { api, cardUrl, silent } from './plants'

const route = useRoute()
const router = useRouter()
const error = ref('')
watch(() => route.params.labelId, async (id, _, cleanup) => {
  if (!id) return
  let active = true
  cleanup(() => { active = false })
  error.value = ''
  try {
    if (!/^[0-9a-f-]{36}$/i.test(id)) throw new Error('Проверьте ссылку на этикетке.')
    const { card, serial } = await fetchApi(api + 'labels/' + id + '/', silent)
    if (active) await router.replace({ ...cardUrl(card), state: { scannedLabel: { card, serial } } })
  } catch (e) {
    if (active) error.value = e.message
  }
}, { immediate: true })
</script>
