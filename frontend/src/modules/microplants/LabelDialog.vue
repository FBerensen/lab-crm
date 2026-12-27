<template>
  <dialog ref="dialog" class="label-dialog" aria-labelledby="label-title" @cancel="busy && $event.preventDefault()" @close="emit('close')">
    <header>
      <div>
        <span class="mp-kicker">{{ multi ? 'Образцы · ' + cards.length : card.code }} · TSC TE200</span>
        <h2 id="label-title">Печать этикеток</h2>
      </div>
      <button class="dismiss" type="button" aria-label="Закрыть" :disabled="busy" @click="dialog.close()">
        <UiIcon name="close" />
      </button>
    </header>
    <div v-if="!multi" class="tabs">
      <button v-for="tab in tabs" :key="tab" type="button" :aria-pressed="active === tab"
              :disabled="busy" @click="active = tab">{{ tab }}</button>
    </div>
    <div class="body">
      <p v-if="loadError" class="error" role="alert">{{ loadError }}
        <button class="mp-link" type="button" @click="load()">Обновить</button>
      </p>
      <p v-if="!multi && !preview && !loadError" role="status">Готовим макет…</p>
      <template v-if="active === tabs[0] && (multi || preview)">
        <div class="settings">
          <fieldset :disabled="busy || Boolean(complete)">
            <label>Размер этикетки
              <select v-model="preset">
                <option v-for="[w, h] in sizes" :key="w + 'x' + h" :value="w + 'x' + h">{{ w }} × {{ h }} мм</option>
                <option value="custom">Свой размер</option>
              </select>
            </label>
            <div v-if="preset === 'custom'" class="custom">
              <label>Ширина, мм<input v-model.number="customW" type="number" min="30" max="108" step="1" /></label>
              <label>Высота, мм<input v-model.number="customH" type="number" min="20" max="100" step="1" /></label>
            </div>
            <template v-if="multi">
              <div class="batch-head">
                <b>Этикетки по образцам</b>
                <button class="mp-link" type="button" @click="amounts.fill(1)">По одной</button>
              </div>
              <div class="batch-list">
                <div v-for="(row, i) in cards" :key="row.token" class="batch-row" :class="{ current: selected === i }">
                  <button type="button" :aria-pressed="selected === i" :title="'Показать макет ' + row.code" @click="selected = i">
                    <b>{{ row.code }}</b>
                    <small>{{ [row.crop, row.variety].filter(Boolean).join(' · ') }}</small>
                  </button>
                  <input v-model.number="amounts[i]" :aria-label="'Количество для ' + row.code" type="number"
                         min="1" max="50" step="1" inputmode="numeric" @focus="selected = i" />
                </div>
              </div>
              <small aria-live="polite">Всего {{ total }} из 50 этикеток</small>
            </template>
            <template v-else>
              <label for="label-count">Количество этикеток</label>
              <div class="stepper">
                <button type="button" aria-label="Уменьшить количество" :disabled="!validCount || count <= 1" @click="count--">−</button>
                <input id="label-count" v-model.number="count" type="number" min="1" max="50" step="1" inputmode="numeric" />
                <button type="button" aria-label="Увеличить количество" :disabled="!validCount || count >= 50" @click="count++">+</button>
              </div>
              <button v-if="card.quantity > 1 && card.quantity <= 50" class="mp-link shortcut" type="button"
                      @click="count = card.quantity">Как в паспорте · {{ card.quantity }} шт.</button>
              <small v-else>От 1 до 50 за один выпуск</small>
            </template>
            <label>Способ печати
              <select v-model="method">
                <option value="driver">Через драйвер Windows</option>
                <option value="tspl">Файл TSPL для принтера</option>
              </select>
            </label>
            <label v-if="method === 'tspl'">Зазор между этикетками, мм
              <input v-model.number="gap" type="number" min="0" max="10" step="1" />
            </label>
          </fieldset>
          <div class="preview">
            <div class="preview-head">Макет {{ multi ? card.code : '' }} <span>203 dpi</span></div>
            <div class="paper">
              <img v-if="mock.src" :src="mock.src" alt="Пример расположения QR-кода и текста" />
              <span v-else-if="loading" role="status">Готовим макет…</span>
              <span v-else class="error">{{ mock.error }}</span>
            </div>
            <div v-if="mock.src" class="dimensions">{{ width }} × {{ height }} мм · {{ width * 8 }} × {{ height * 8 }} точек</div>
            <small>Номер и QR в макете показаны для примера. Каждая этикетка получит собственные.</small>
          </div>
        </div>
        <p v-if="mock.clipped" class="warn">Длинная подпись сокращена на макете. Для полного текста выберите больший размер.</p>
        <p v-if="session.demo_wifi" class="warn">Демо по Wi-Fi. Напечатанные ссылки работают до закрытия программы на ПК.</p>
        <p v-else-if="local" class="warn">Адрес доступен только на этом компьютере. {{ session.demo ? 'Для проверки с телефона используйте Demo-WiFi.bat.' : 'Настройте сетевой адрес CRM перед печатью.' }}</p>
        <p v-if="method === 'driver'" class="tip">
          В окне печати выберите <b>TSC TE200</b>, такой же формат бумаги, масштаб 100 %, без полей и колонтитулов.
          Оставьте <b>одну копию</b>. Количество задаётся здесь.
        </p>
        <p v-else class="tip">Файл .prn для передачи в принтер в режиме RAW. Каждый экземпляр уже включён в файл. Отправьте его один раз.</p>
        <p v-if="!validCount" role="alert" class="error">Укажите целое число от 1 до 50 для каждого образца. В одном задании до 50 этикеток.</p>
        <p v-if="!validGap" role="alert" class="error">Укажите целый зазор от 0 до 10 мм.</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <div v-if="complete" class="done" role="status">
          <strong>{{ complete }}</strong>
          <span>Номера сохранены в журнале. При отмене печати они останутся занятыми.</span>
        </div>
        <footer>
          <button type="button" class="mp-btn" :disabled="busy" @click="dialog.close()">{{ complete ? 'Готово' : 'Отмена' }}</button>
          <button v-if="complete && !multi" type="button" class="primary" @click="nextBatch">Новая серия</button>
          <button v-if="!complete" type="button" class="primary" :disabled="!validCount || !validGap || busy || !mock.src" @click="issue">
            {{ busy ? 'Готовим этикетки…' : method === 'driver' ? 'Печатать' : 'Скачать .prn' }}
            <template v-if="!busy && validCount"> · {{ total }} шт.</template>
          </button>
        </footer>
      </template>
      <template v-if="active === tabs[1]">
        <p class="tip">Здесь хранятся выданные номера, включая отменённые задания. Принтер не сообщает CRM, вышла ли бумага.</p>
        <p v-if="preview && !history.length">Для этого образца ещё нет этикеток.</p>
        <div v-for="item in history" :key="item.token" class="history-row">
          <router-link :to="{ name: 'plantlabel', params: { labelId: item.token } }" class="mp-link">{{ item.serial }} ↗</router-link>
          <span>{{ item.actor }}</span>
          <small>{{ new Date(item.created_at).toLocaleString('ru-RU') }}</small>
        </div>
        <button v-if="cursor" type="button" class="mp-link" :disabled="loading" @click="load(cursor)">Более ранние этикетки</button>
      </template>
    </div>
    <iframe ref="frame" title="Страницы для принтера" tabindex="-1" aria-hidden="true"></iframe>
  </dialog>
</template>

<script setup>
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import UiIcon from '../../components/UiIcon.vue'
import { fetchApi, postApi, session } from '../../services/api'
import { requestUid } from '../../services/requestUid'
import { api, silent } from './plants'
import { sizes, renderLabel, printPages, printerFile, downloadJob } from './thermal'

const props = defineProps({ card: Object, cards: Array, local: Boolean })
const emit = defineEmits(['close', 'issued'])
const multi = Boolean(props.cards)
const cards = props.cards || [props.card]
const selected = ref(0)
const card = computed(() => cards[selected.value])
const endpoint = computed(() => api + card.value.token + '/labels/')
const tabs = ['Настройки', 'Журнал выпуска']
const active = ref(tabs[0])
const dialog = ref(null)
const frame = ref(null)
const history = shallowRef([])
const cursor = ref(null)
const preview = shallowRef(null)
const loading = ref(false)
const loadError = ref('')
const error = ref('')
const complete = ref('')
const busy = ref(false)
const method = ref('driver')
const gap = ref(2)
const count = ref(1)
const amounts = ref(cards.map(() => 1))
const items = computed(() => cards.map(({ token, revision }, index) => ({
  token, revision, count: multi ? amounts.value[index] : count.value,
})))
const total = computed(() => items.value.reduce((sum, item) => sum + Number(item.count || 0), 0))
const validCount = computed(() => total.value <= 50 && items.value.every(item => Number.isInteger(item.count) && item.count > 0))
const validGap = computed(() => method.value !== 'tspl' || (Number.isInteger(gap.value) && gap.value >= 0 && gap.value <= 10))
const preset = ref('58x40')
const customW = ref(58)
const customH = ref(40)
const dimensions = computed(() => preset.value === 'custom' ? [customW.value, customH.value] : preset.value.split('x').map(Number))
const width = computed(() => dimensions.value[0])
const height = computed(() => dimensions.value[1])
const cacheKey = 'labcrm.te200.paper'
try {
  const saved = JSON.parse(localStorage.getItem(cacheKey))
  if (saved && Number.isInteger(saved.width) && Number.isInteger(saved.height)) {
    customW.value = saved.width
    customH.value = saved.height
    const known = sizes.some(([w, h]) => w === saved.width && h === saved.height)
    preset.value = known ? saved.width + 'x' + saved.height : 'custom'
  }
} catch { /* Печать доступна и при отключённом локальном хранилище. */ }

const mock = computed(() => {
  if (!preview.value) return {}
  try {
    const example = { modules: preview.value, serial: 'L000000-000000' }
    const { canvas, clipped } = renderLabel(card.value, example, width.value, height.value)
    return { src: canvas.toDataURL(), clipped: clipped.length > 0 }
  } catch (e) {
    return { error: e.message }
  }
})

const previews = new Map()
watch(selected, () => load())
async function load(before = null) {
  const path = endpoint.value
  loadError.value = ''
  if (multi) {
    preview.value = previews.get(path)
    if (preview.value) {
      loading.value = false
      return
    }
  }
  loading.value = true
  try {
    const data = await fetchApi(path + (before ? '?before=' + before : '?preview=1'), silent)
    if (multi) previews.set(path, data.preview)
    if (path !== endpoint.value) return
    if (!before) preview.value = data.preview
    history.value = before ? history.value.concat(data.rows) : data.rows
    cursor.value = data.next
  } catch (e) {
    if (path === endpoint.value) loadError.value = e.message
  } finally { if (path === endpoint.value) loading.value = false }
}

let request = null
function nextBatch() {
  request = null
  complete.value = ''
  error.value = ''
}

async function issue() {
  if (busy.value || complete.value || !validCount.value || !validGap.value || !mock.value.src) return
  busy.value = true
  error.value = ''
  const w = width.value
  const h = height.value
  const n = total.value
  const output = method.value
  const key = JSON.stringify(items.value)
  if (request?.key !== key) request = { uid: requestUid(), key }
  try {
    const payload = multi ? { items: items.value } : { count: n, revision: card.value.revision }
    const { labels } = await postApi(multi ? api + 'labels/' : endpoint.value, { uid: request.uid, ...payload })
    if (!frame.value?.isConnected) return
    const order = items.value.flatMap((item, i) => Array(item.count).fill(cards[i]))
    if (labels.length !== n || labels.some((label, i) => label.card !== order[i].token) ||
        new Set(labels.map(label => label.token)).size !== n) {
      throw new Error('Состав этикеток не совпадает с заданием. Проверьте журнал выпуска.')
    }
    const pages = labels.map((label, i) => renderLabel(order[i], label, w, h).canvas)
    const range = n > 1 ? labels[0].serial + ' … ' + labels[n - 1].serial : labels[0].serial
    try {
      localStorage.setItem(cacheKey, JSON.stringify({ width: w, height: h }))
    } catch { /* Настройка останется только до закрытия окна. */ }
    if (output === 'driver') await printPages(pages, w, h, frame.value)
    else downloadJob(printerFile(pages, w, h, gap.value), labels[0].serial)
    complete.value = (output === 'driver' ? 'Подготовлено к печати · ' : 'Файл сформирован · ') + range
    emit('issued')
    if (!multi) await load()
  } catch (e) {
    error.value = e.message
  } finally { busy.value = false }
}

onMounted(() => { dialog.value.showModal(); load() })
</script>

<style scoped>
.label-dialog { width: min(755px, calc(100vw - 24px)); max-height: 92dvh; padding: 0; border: 0; border-radius: 20px; color: #152f3e; box-shadow: 0 25px 90px #0e354963; overscroll-behavior: contain; }
.label-dialog::backdrop { background: #0e293a87; }
header, footer, .tabs, .preview-head, .history-row { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
header, .preview-head, .history-row { justify-content: space-between; }
header { padding: 20px 24px 12px; }
header h2 { font-size: 23px; margin: 4px 0 0; }
.body { padding: 20px 24px 22px; }
.dismiss, .tabs button, .stepper button { font: inherit; background: transparent; padding: 0; color: #486474; border: none; cursor: pointer; }
.dismiss { display: grid; place-items: center; width: 36px; height: 36px; background: #edf4f6; border-radius: 50%; }
.dismiss svg { width: 19px; height: 19px; }
.tabs { padding: 0 24px; gap: 20px; border-bottom: 1px solid #dfe9eb; }
.tabs button { padding: 10px 0; font-size: 14px; font-weight: 650; border-bottom: 3px solid transparent; }
.tabs button[aria-pressed=true] { border-color: #078271; color: #036356; }
.settings { display: grid; grid-template-columns: minmax(0, .85fr) minmax(0, 1.15fr); gap: 22px; }
fieldset { border: 0; padding: 0; margin: 0; min-width: 0; }
label { display: block; font-size: 14px; font-weight: 650; color: #31475b; }
label:not(:first-child) { margin-top: 15px; }
label select, label input { display: block; margin-top: 6px; }
.custom { display: flex; gap: 10px; align-items: end; }
.custom label { min-width: 0; }
.batch-head { display: flex; align-items: center; justify-content: space-between; gap: 5px; font-size: 14px; margin: 15px 0 7px; }
.batch-head button { font-size: 13px; }
.batch-list { display: grid; gap: 4px; max-height: 192px; overflow-y: auto; margin-bottom: 6px; }
.batch-row { display: grid; grid-template-columns: minmax(0, 1fr) 66px; align-items: center; gap: 7px; padding: 5px 7px; border: 1px solid #dfe9eb; border-radius: 10px; }
.batch-row.current { border-color: #078271; background: #eaf8f4; }
.batch-row button { text-align: left; cursor: pointer; color: #155346; font: inherit; font-size: 14px; min-width: 0; background: transparent; padding: 2px; border: 0; }
.batch-row b, .batch-row small { display: block; text-overflow: ellipsis; overflow: hidden; white-space: nowrap; }
.batch-row input { text-align: center; width: 100%; padding: 7px 4px; }
.preview-head { overflow-wrap: anywhere; }
.stepper { display: grid; grid-template-columns: 44px 1fr 44px; margin-top: 6px; }
.stepper input { border-radius: 0; text-align: center; appearance: textfield; }
.stepper input::-webkit-inner-spin-button { appearance: none; }
.stepper button { background: #f0f6f7; border: 1px solid #cbd9e3; border-radius: 8px 0 0 8px; border-right: 0; font-size: 22px; }
.stepper button:last-child { border-radius: 0 8px 8px 0; border-right: 1px solid #cbd9e3; border-left: none; }
.stepper button:disabled { color: #9eb4bf; }
button.shortcut { font-size: 13px; }
.preview { background: #eef4f5; border-radius: 14px; display: flex; flex-direction: column; padding: 16px; gap: 10px; align-items: center; }
.preview-head { width: 100%; color: #294354; font-size: 14px; font-weight: 650; }
.preview-head span { font-size: 12px; padding: 3px 8px; border-radius: 6px; background: #dde8eb; }
.paper { flex: 1; display: grid; place-items: center; width: 100%; min-height: 105px; }
.paper img { width: 100%; max-height: 206px; object-fit: contain; filter: drop-shadow(0 3px 5px #11313d14); }
.dimensions { font-size: 13px; color: #264357; font-weight: 600; }
.preview small { text-align: center; font-size: 12px; line-height: 1.4; }
.tip, .warn, .done { margin: 12px 0 0; padding: 11px 14px; border-radius: 10px; font-size: 13px; color: #315466; background: #f0f6fa; line-height: 1.55; }
.warn { color: #87541b; background: #fff6e3; }
.done { color: #0d604e; background: #e2f6ec; display: grid; gap: 5px; }
footer { margin-top: 18px; justify-content: end; }
.history-row { border-bottom: 1px solid #e0eaef; padding: 12px 0; font-size: 14px; }
.history-row a { font-family: ui-monospace, monospace; }
iframe { position: fixed; width: 1px; height: 1px; opacity: 0; border: none; pointer-events: none; }
@media (max-width: 650px) {
  .body, header { padding: 15px; }
  .settings { grid-template-columns: 1fr; gap: 15px; }
  .tabs { gap: 13px; padding: 0 15px; }
  .preview { padding: 12px; }
  .paper img { max-height: 140px; }
  footer { justify-content: stretch; }
  footer button { flex-grow: 1; }
  .custom { flex-wrap: wrap; }
}
</style>
