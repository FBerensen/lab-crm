<template>
  <div v-if="data.pages > 1" class="p-pager">
    <button class="p-btn" :disabled="busy || data.page === 1" @click="$emit('page', data.page - 1)">Назад</button>
    <span>{{ data.page }} из {{ data.pages }}</span>
    <button class="p-btn" :disabled="busy || data.page === data.pages" @click="$emit('page', data.page + 1)">Далее</button>
  </div>
</template>
<script setup>
defineProps({ data: Object, busy: Boolean })
defineEmits(['page'])
</script>
