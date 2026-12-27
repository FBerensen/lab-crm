<template>
  <div class="mp-lookup">
    <span class="mp-caption">{{ label }}</span>
    <div v-if="modelValue" class="mp-line">
      <strong>{{ display(modelValue) }}</strong>
      <button type="button" class="mp-link" @click="clear">Сменить</button>
    </div>
    <template v-else>
      <div class="mp-line">
        <input v-model.trim="query" type="search" :placeholder="placeholder" :aria-label="label" maxlength="80"
               @focus="opened = true" @keydown.enter.prevent="opened = true" />
        <button type="button" class="mp-btn" :aria-expanded="opened" @click="opened = !opened">{{ opened ? 'Свернуть' : 'Выбрать' }}</button>
      </div>
      <div v-if="opened" class="mp-hits">
        <small v-if="error" class="error" role="alert">{{ error }}</small>
        <small v-else-if="busy">Поиск…</small>
        <template v-else>
          <small v-if="!rows.length">Совпадений нет. Уточните запрос.</small>
          <button v-for="row in rows" :key="row.token || row.id" type="button" @click="choose(row)">{{ display(row) }}</button>
          <small v-if="more">Показаны первые совпадения. Уточните запрос.</small>
        </template>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, shallowRef, watch } from 'vue'
import { fetchApi } from '../../services/api'
import { formatTime } from '../natcenter/stages'
import { api, silent, number } from './plants'

const props = defineProps({ modelValue: Object, kind: String, since: String, label: String, placeholder: String })
const emit = defineEmits(['update:modelValue'])
const query = ref('')
const opened = ref(false)
const rows = shallowRef([])
const busy = ref(false)
const more = ref(false)
const error = ref('')
function display(row) {
  const values = props.kind === 'movements'
    ? ['№' + row.id, row.code, row.title, number(row.quantity) + ' ' + row.unit, formatTime(row.date)]
    : [row.code, row.title || row.crop, row.variety, row.prepared_by?.name]
  return values.filter(Boolean).join(' · ')
}
function choose(row) {
  opened.value = false
  query.value = ''
  emit('update:modelValue', row)
}
function clear() {
  choose(null)
  opened.value = true
}
watch([opened, query], ([show, q], _, onCleanup) => {
  if (!show) return
  busy.value = true
  error.value = ''
  let stale = false
  const timer = setTimeout(async () => {
    try {
      const prefix = props.kind ? props.kind + '/' : ''
      const params = new URLSearchParams({ q, lookup: '1' })
      if (props.since) params.set('since', props.since)
      const data = await fetchApi(api + prefix + '?' + params, silent)
      if (!stale) {
        rows.value = data.rows
        more.value = data.more
      }
    } catch (e) {
      if (!stale) error.value = e.message
    } finally { if (!stale) busy.value = false }
  }, q ? 240 : 0)
  onCleanup(() => { stale = true; clearTimeout(timer) })
})
</script>

<style scoped>
.mp-line { display: flex; gap: 8px; align-items: center; justify-content: space-between; }
.mp-lookup .mp-caption { display: block; margin-bottom: 6px; }
.mp-line strong { font-size: 14px; }
.mp-hits { display: grid; max-height: 184px; overflow: auto; margin: 4px 0; border-radius: 9px; background: #f2f7fa; }
.mp-hits :is(button, small) { padding: 10px 12px; }
.mp-hits button { background: none; color: #15574e; text-align: left; font-weight: 600; border: 0; border-bottom: 1px solid #dfe7ef; }
.mp-hits button:hover { background: #def2ed; }
</style>
