<template>
  <aside v-if="tips.length" class="card tips" aria-label="Проверенные материалы">
    <h3>Проверенные материалы по разделу</h3>
    <div v-for="tip in tips" :key="tip.id">
      <strong>{{ tip.title }}</strong>
      <p>{{ tip.summary }}</p>
    </div>
    <router-link to="/knowledge">База знаний</router-link>
  </aside>
</template>

<script setup>
import { ref, watch } from 'vue'
import { fetchApi } from '../services/api'

const props = defineProps({
  module: { type: String, required: true }
})

const tips = ref([])
watch(() => props.module, async (module, previous, onCleanup) => {
  tips.value = []
  if (!module) return
  let current = true
  onCleanup(() => { current = false })
  try {
    const data = await fetchApi('/api/knowledge/?module=' + encodeURIComponent(module))
    if (current) {
      tips.value = data.articles.filter(tip => tip.is_verified && tip.verified_by && tip.verified_at)
    }
  } catch {
    // The global API error handler displays the retry action.
  }
}, { immediate: true })
</script>

<style scoped>
.tips { border-left: 4px solid #08695e; font-size: 14px; overflow-wrap: anywhere; }
.tips p { color: #475569; margin: 4px 0 14px; }
.tips a { color: #08695e; font-weight: 600; }
</style>
