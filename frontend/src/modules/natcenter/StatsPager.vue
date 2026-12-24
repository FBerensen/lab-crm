<template>
  <div v-if="result.pages > 1" class="pager">
    <button type="button" :disabled="busy || result.page <= 1" @click="$emit('change', result.page - 1)">Назад</button>
    <span aria-live="polite">{{ result.page }} из {{ result.pages }}</span>
    <button type="button" :disabled="busy || result.page >= result.pages" @click="$emit('change', result.page + 1)">Далее</button>
  </div>
</template>
<script setup>
defineProps({ result: Object, busy: Boolean })
defineEmits(['change'])
</script>
<style scoped>
@import './reports.css';
.pager { justify-content: center; }
</style>
