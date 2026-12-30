<template>
  <section class="card p-form">
    <div class="p-row">
      <h3>Отбор и выделение ДНК</h3>
      <button v-if="sample.can_edit && !draft" type="button" class="p-btn" @click="edit">Изменить</button>
    </div>
    <template v-if="!draft">
      <dl class="p-facts">
        <div><dt>Способ отбора</dt><dd>{{ sample.type || 'Не указан' }}</dd></div>
        <div><dt>Метод выделения ДНК</dt><dd>{{ info.extraction_method || 'Не указан' }}</dd></div>
        <div><dt>Дата выделения ДНК</dt><dd>{{ formatTime(info.extracted_on) || 'Не указана' }}</dd></div>
        <div><dt>Очистка РНКазой</dt><dd>{{ info.rnase == null ? 'Нет данных' : info.rnase ? 'Да' : 'Нет' }}</dd></div>
        <div><dt>Растворитель</dt><dd>{{ info.solvent || 'Не указан' }}</dd></div>
      </dl>
      <p v-if="info.updated_by" class="p-muted">Изменил(а) {{ info.updated_by }} · {{ formatTime(info.updated_at) }}</p>
    </template>
    <form v-else @submit.prevent="save">
      <p class="p-muted">Изменения относятся только к пробе {{ sample.code }}. Записи Наццентра сохраняются отдельно.</p>
      <div class="p-fields">
        <label>Способ отбора
          <select v-model="draft.sample_type">
            <option value="">Не указан</option><option value="genotype">Генотип</option><option value="bulk">Bulk-проба</option>
          </select>
        </label>
        <label>Метод выделения ДНК<input v-model.trim="draft.extraction_method" maxlength="160" /></label>
        <label>Дата выделения ДНК<input type="date" v-model="draft.extracted_on" :min="sample.sampling_date || undefined" /></label>
        <label>Очистка РНКазой
          <select v-model="draft.rnase">
            <option :value="null">Нет данных</option><option :value="true">Да</option><option :value="false">Нет</option>
          </select>
        </label>
        <label>Растворитель<input v-model.trim="draft.solvent" maxlength="160" /></label>
      </div>
      <p class="error" role="alert" v-if="error">{{ error }}</p>
      <div class="p-actions">
        <button class="primary" :disabled="saving">Сохранить</button>
        <button class="p-btn" type="button" :disabled="saving" @click="cancel">Отмена</button>
      </div>
    </form>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'
import { postApi } from '../../services/api'
import { formatTime } from '../natcenter/stages'

const props = defineProps({ sample: { type: Object, required: true } })
const emit = defineEmits(['changed'])
const draft = ref(null)
const info = computed(() => props.sample.preparation)
const saving = ref(false)
const error = ref('')
function edit() {
  error.value = ''
  const { revision, sample_type, extraction_method, extracted_on, rnase, solvent } = info.value
  draft.value = { revision, sample_type, extraction_method, extracted_on: extracted_on || '', rnase, solvent }
}
function cancel() {
  draft.value = null
  if (error.value) emit('changed')
}
async function save() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    await postApi('/api/passports/sample/' + props.sample.id + '/preparation/', draft.value)
    draft.value = null
    emit('changed')
  } catch (e) {
    error.value = e.message
  } finally {
    saving.value = false
  }
}
</script>
