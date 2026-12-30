<template>
  <form class="card record" @submit.prevent="save">
    <h2>ВИР им. Н.И. Вавилова · Рестрикция</h2>
    <p v-if="document">{{ document.crop || 'Без культуры' }} · {{ document.marker }} · {{ document.title }} · версия {{ document.version }}</p>
    <p class="no-print">Регистрационный бланк. Сохранение не изменяет остатки на складе.</p>
    <div class="fields">
      <label>Название записи<input v-model.trim="form.title" required maxlength="240" /></label>
      <label>Дата<input v-model="day" required type="date" :max="today" /></label>
      <label>Блок / выборка<input v-model.trim="form.block_ref" maxlength="120" /></label>
      <label>Количество проб<input v-model.number="form.samples_count" type="number" min="1" step="1" required /></label>
      <label>№ бумажного экземпляра<input v-model.trim="form.paper_ref" maxlength="120" /></label>
      <label>Исполнитель<input readonly :value="author" /></label>
    </div>
    <label>Примечание<textarea v-model="form.program_notes" class="no-print" rows="4" maxlength="2000" /></label>
    <p class="paper">{{ form.program_notes }}</p>
    <p class="paper">Подпись __________________</p>
    <div class="actions no-print">
      <button class="primary" type="submit" :disabled="saving || !today || !!saved">{{ saving ? 'Сохраняем…' : 'Сохранить в папку автора' }}</button>
      <button type="button" @click="$emit('print')">Печать</button>
      <a v-if="saved" :href="saved.download" download>Скачать XLSX № {{ saved.id }}</a>
    </div>
    <p v-if="message" role="status" class="no-print">{{ message }}</p>
  </form>
</template>

<script setup>
import { ref, reactive, watch } from 'vue'
import { postApi } from '../../services/api'
const props = defineProps({ author: String, today: String, document: Object })
const emit = defineEmits(['saved', 'print'])
const form = reactive({ title: '', block_ref: '', samples_count: null, paper_ref: '', program_notes: '' })
const day = ref('')
const message = ref('')
const saved = ref(null)
const saving = ref(false)
watch(() => props.today, today => { if (!day.value) day.value = today }, { immediate: true })
watch([form, day, () => props.document], () => { saved.value = null; message.value = '' })

async function save() {
  if (saving.value || saved.value) return
  saving.value = true
  try {
    saved.value = await postApi('/api/assays/', {
      ...form, assay_type: 'restriction', actual_day: day.value, document_id: props.document?.id
    })
    message.value = 'Бланк сохранён в папке автора.'
    emit('saved', saved.value.id)
  } catch (e) {
    message.value = e.message
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.record { overflow-wrap:anywhere; }
h2 { margin:0 0 14px; font-size:20px; }
.fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr)); gap:14px; margin:18px 0; }
label { display:grid; min-width:0; gap:6px; font-size:14px; font-weight:600; }
input, textarea, button { min-width:0; padding:11px; border:1px solid #c5d3df; border-radius:8px; font:inherit; font-weight:400; }
input[readonly] { background:#f1f5f9; }
.actions { display:flex; gap:12px; margin-top:18px; align-items:center; flex-wrap:wrap; }
button { cursor:pointer; }
p { color:#475869; font-size:14px; }
.paper { display:none; }
@media print {
  .no-print { display:none !important; }
  .paper { display:block; white-space:pre-wrap; }
  .record { border:none; box-shadow:none; padding:0; }
}
</style>
