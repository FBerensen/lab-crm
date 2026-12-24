<template>
  <dialog ref="dialog" :aria-label="title" @close="$emit('close')">
    <header>
      <div>
        <small>{{ subtitle }}</small>
        <h2>{{ title }}</h2>
      </div>
      <button class="close" type="button" aria-label="Закрыть" @click="dialog.close()">×</button>
    </header>
    <div class="body">
      <slot />
    </div>
  </dialog>
</template>
<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
defineProps({ title: String, subtitle: String })
defineEmits(['close'])
const dialog = ref(null)
onMounted(() => dialog.value.showModal())
onBeforeUnmount(() => dialog.value.close())
</script>
<style scoped>
@import './dialogs.css';
dialog { width: min(810px, calc(100vw - 24px)); max-height: 90dvh; overscroll-behavior: contain; }
header { position: sticky; top: 0; z-index: 1; background: white; }
h2 { margin: 4px 0 0; }
.body { font-variant-numeric: tabular-nums; }
@media (max-width: 580px) {
  header, .body { padding: 14px; }
  h2 { font-size: 17px; }
}
</style>
