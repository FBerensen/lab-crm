<template>
  <section class="mp-label card">
    <div class="label-head">
      <span class="mp-kicker">QR-паспорт</span>
      <span v-if="session.demo_wifi" class="network"><UiIcon name="wifi" /> Wi-Fi</span>
      <span v-else class="network"><UiIcon name="phone" /> {{ local ? 'На этом ПК' : 'С телефона' }}</span>
    </div>
    <div class="mp-label-print">
      <button v-if="!failed" class="qr" type="button" aria-label="Увеличить QR-код" title="Увеличить QR-код"
              @click="enlarge">
        <img :src="api + card.token + '/qr/'" :alt="'QR-код для ' + card.code"
             width="204" height="204" @error="failed = true" />
      </button>
      <strong>{{ card.code }}</strong>
    </div>
    <p v-if="scanned" class="scan">Этикетка <b>{{ scanned }}</b></p>
    <p v-if="failed" class="error" role="alert">QR-код не загрузился. Обновите страницу или скопируйте ссылку.</p>
    <p v-else-if="session.demo_wifi" class="mp-quiet">Наведите камеру телефона в той же сети на QR-код. Ссылка действует, пока открыто окно запуска.</p>
    <p v-else-if="session.demo" class="mp-quiet">Для проверки с телефона запустите <b>Demo-WiFi.bat</b> и откройте образец заново.</p>
    <p v-else-if="local" class="mp-quiet">Для телефона нужен сетевой адрес CRM. Перед печатью проверьте настройку CRM_PUBLIC_URL.</p>
    <p v-else class="mp-quiet">Отсканируйте камерой телефона. Войдите в CRM, чтобы открыть паспорт.</p>
    <button class="primary" type="button" @click="printing = true">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true">
        <path d="M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6zM17 11h2"/>
      </svg>
      Печать этикеток
    </button>
    <button class="mp-link" type="button" @click="copyLink">{{ copied ? 'Ссылка скопирована' : 'Копировать ссылку' }}</button>
    <input v-if="fallback" ref="linkField" aria-label="Ссылка на паспорт" readonly :value="link" @focus="$event.target.select()" />
    <dialog ref="zoom" class="zoom" aria-label="QR-код паспорта">
      <div class="label-head">
        <strong>{{ card.code }}</strong>
        <button type="button" class="mp-link" @click="zoom.close()">Закрыть</button>
      </div>
      <img v-if="zoomed && !failed" :src="api + card.token + '/qr/'" :alt="'QR-код для ' + card.code" />
      <p v-if="session.demo_wifi">Подключите телефон к сети компьютера и наведите камеру на код.</p>
      <p v-else-if="session.demo || local">Локальная ссылка для этого компьютера.{{ session.demo ? ' Для телефона запустите Demo-WiFi.bat.' : '' }}</p>
      <p v-else>Для открытия паспорта с телефона нужен вход в CRM.</p>
      <small>{{ link.host }}</small>
    </dialog>
    <LabelDialog v-if="printing" :card="card" :local="local" @close="printing = false" />
  </section>
</template>

<script setup>
import { defineAsyncComponent, nextTick, ref } from 'vue'
import { useRouter } from 'vue-router'
import { session } from '../../services/api'
import UiIcon from '../../components/UiIcon.vue'
import { api, cardUrl } from './plants'

const LabelDialog = defineAsyncComponent(() => import('./LabelDialog.vue'))
const props = defineProps({ card: { type: Object, required: true } })
const route = useRouter().resolve(cardUrl(props.card.token))
const link = new URL(route.href, session.value?.microplants_origin || window.location.origin)
const local = ['localhost', '127.0.0.1', '[::1]'].includes(link.hostname)
const scan = window.history.state?.scannedLabel
const scanned = scan?.card === props.card.token ? scan.serial : ''
const printing = ref(false)
const zoom = ref(null)
const zoomed = ref(false)
function enlarge() {
  zoomed.value = true
  zoom.value.showModal()
}
const failed = ref(false)
const copied = ref(false)
const fallback = ref(false)
const linkField = ref(null)

async function copyLink() {
  try {
    await navigator.clipboard.writeText(link.href)
    copied.value = true
    setTimeout(() => { copied.value = false }, 2500)
  } catch {
    fallback.value = true
    await nextTick()
    linkField.value?.focus()
    linkField.value?.select()
  }
}
</script>

<style scoped>
.mp-label { display: flex; flex-direction: column; align-items: center; gap: 12px; }
.label-head, .network { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.label-head { align-self: stretch; justify-content: space-between; }
.network { background: #e3f7ef; color: #116657; font-size: 12px; font-weight: 650; padding: 5px 10px; border-radius: 100px; }
.network svg { width: 15px; height: 15px; }
.mp-label-print { display: grid; justify-items: center; gap: 8px; max-width: 100%; }
.qr { max-width: 100%; width: 200px; border-radius: 14px; background: white; border: 1px solid #dce8e7; overflow: hidden; padding: 0; cursor: zoom-in; }
.qr:hover { border-color: #159181; }
.qr img, .zoom img { width: 100%; height: auto; display: block; }
.zoom { box-sizing: border-box; width: min(90vw, 66dvh, 570px); max-height: 92dvh; border: none; border-radius: 20px; padding: 18px 24px; text-align: center; color: #17364b; }
.zoom::backdrop { background: #102437aa; }
.zoom p { margin: 0 0 7px; }
.mp-label-print strong { font-size: 18px; letter-spacing: .03em; }
.mp-label > p { margin: 0; line-height: 1.5; text-align: center; }
.mp-label > .primary { width: 100%; gap: 9px; }
.mp-label > .primary svg { width: 18px; height: 18px; }
.mp-label > .mp-link { padding: 0; font-size: 14px; }
.scan { color: #1b4e56; font-size: 14px; }
@media print {
  .mp-label { display: none; }
}
</style>
