<template>
  <section class="mp-label card">
    <div class="mp-label-print">
      <img v-if="!failed" :src="api + card.token + '/qr/'" :alt="'QR-код для ' + card.code"
           width="160" height="160" @load="ready = true" @error="failed = true" />
      <div>
        <span class="mp-kicker">Паспорт образца</span>
        <strong>{{ card.code }}</strong>
        <span>{{ [card.crop, card.variety].filter(Boolean).join(' · ') }}</span>
        <small v-if="card.catalogue">Кат. № {{ card.catalogue }}</small>
      </div>
    </div>
    <p v-if="failed" class="error" role="alert">QR-код не загрузился. Обновите страницу или скопируйте ссылку.</p>
    <p v-else-if="local" class="mp-quiet">Сейчас адрес локальный. Чтобы открыть паспорт с телефона, используйте сетевой адрес CRM.</p>
    <p v-else class="mp-quiet">Наведите камеру телефона на QR-код. Для просмотра нужен вход в CRM.</p>
    <div class="mp-row">
      <button class="mp-btn" type="button" :disabled="!ready" @click="printLabel">Печать этикетки</button>
      <button class="mp-link" type="button" @click="copyLink">Копировать ссылку</button>
    </div>
    <p v-if="copied" role="status">Ссылка скопирована</p>
    <input v-if="fallback" ref="linkField" aria-label="Ссылка на паспорт" readonly :value="link" @focus="$event.target.select()" />
  </section>
</template>

<script setup>
import { nextTick, ref } from 'vue'
import { useRouter } from 'vue-router'
import { session } from '../../services/api'
import { api } from './plants'

const props = defineProps({ card: { type: Object, required: true } })
const route = useRouter().resolve({ name: 'microplant', params: { token: props.card.token } })
const link = new URL(route.href, session.value?.microplants_origin || window.location.origin)
const local = ['localhost', '127.0.0.1', '[::1]'].includes(link.hostname)
const ready = ref(false)
const failed = ref(false)
const copied = ref(false)
const fallback = ref(false)
const linkField = ref(null)

function printLabel() { window.print() }
async function copyLink() {
  try {
    await navigator.clipboard.writeText(link.href)
    copied.value = true
  } catch {
    fallback.value = true
    await nextTick()
    linkField.value?.focus()
    linkField.value?.select()
  }
}
</script>

<style>
.mp-label-print { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.mp-label-print img { background: white; width: clamp(110px, 12vw, 156px); height: auto; aspect-ratio: 1; }
.mp-label-print div { display: grid; flex: 1 1 112px; min-width: 0; gap: 5px; }
.mp-label-print strong { font-size: 19px; }
.mp-label .mp-quiet { margin: 8px 0 16px; }
.mp-label .mp-row { justify-content: flex-start; }
@media print {
  body:has(.mp-label-print) > :not(#app), .mp :not(:has(.mp-label-print)):not(.mp-label-print, .mp-label-print *) { display: none !important; }
  .mp :has(.mp-label-print) { display: block !important; padding: 0 !important; margin: 0 !important; border: 0; box-shadow: none; }
  .mp-label-print { width: 68mm; padding: 2mm; color: black; border: 1px solid #bbb; gap: 2mm; break-inside: avoid; }
  .mp-label-print img { width: 28mm; height: 28mm; }
  .mp .mp-label-print div { flex-basis: 30mm; gap: 1mm; }
  .mp .mp-label-print strong { font-size: 12pt; }
  .mp .mp-label-print :is(span, small) { color: black; font-size: 8pt; }
}
</style>
