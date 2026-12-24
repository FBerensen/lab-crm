<template>
  <form class="dates" @submit.prevent="apply">
    <label>С даты
      <input v-model="start" type="date" name="start" :max="end || '9999-12-31'" min="0002-01-01" />
    </label>
    <label>По дату
      <input v-model="end" type="date" name="end" :min="start || '0002-01-01'" max="9999-12-31" />
    </label>
    <button class="primary" type="submit" :disabled="loading">Показать</button>
    <button type="button" :disabled="loading" @click="reset">За всё время</button>
  </form>
</template>
<script setup>
import { ref } from 'vue'
defineProps({ loading: Boolean })
const emit = defineEmits(['change'])
const start = ref('')
const end = ref('')
function apply() {
  emit('change', { start: start.value, end: end.value })
}
function reset() {
  start.value = end.value = ''
  apply()
}
</script>
<style scoped>
@import './reports.css';
</style>
