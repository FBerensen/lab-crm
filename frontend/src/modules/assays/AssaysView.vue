<template>
  <div class="vniir-page">
    <header class="mode-bar no-print">
      <h1>ПЦР и рестрикция</h1>
      <div class="segmented" role="group" aria-label="Вид бланка">
        <button v-for="(label, key) in modes" :key="key" :aria-pressed="kind === key" @click="kind = key">{{ label }}</button>
      </div>
    </header>
    <div v-if="offerBooking" class="booking-offer no-print" role="status">
      <strong>{{ bookingId ? 'Запись по бланку №' + bookingId : 'Перейти к записи на приборы?' }}</strong>
      <router-link :to="bookingLink('pcr')" :target="bookingId ? '_self' : '_blank'">ПЦР</router-link>
      <router-link :to="bookingLink('gels')" :target="bookingId ? '_self' : '_blank'">Гель-электрофорез</router-link>
      <button class="tb-btn" @click="offerBooking = false">Позже</button>
    </div>
    <ProtocolPicker v-for="(_, key) in modes" v-show="kind === key" :key="key" v-model="documents[key]"
                    :kind="key" class="no-print" />
    <RestrictionRecord v-show="kind === 'restriction'" :author="authorSign" :today="today" :document="documents.restriction"
                       @saved="afterRecord" @print="printBlank" />
    <section v-show="kind === 'pcr'">
    <div class="toolbar no-print">
      <div class="toolbar-row">
        <div class="toolbar-group">
          <label><strong>Шаблон ВИР</strong></label>
          <select v-model="selectedPresetKey" @change="applyPreset" class="tb-select">
            <option value="">Ранее сохранённые шаблоны без культуры</option>
            <option v-for="p in presets" :key="p.key" :value="p.key">
              {{ p.title }} ({{ p.buffer_hint }})
            </option>
          </select>
        </div>

        <div class="toolbar-group">
          <button
            @click="setPrimerMode(2)"
            :class="['tb-btn', primerMode === 2 ? 'tb-btn-active' : '']"
          >
            2 праймера
          </button>
          <button
            @click="setPrimerMode(3)"
            :class="['tb-btn', primerMode === 3 ? 'tb-btn-active' : '']"
          >
            3 праймера
          </button>
          <button v-if="!showTaCalc" @click="showTaCalc = true" class="tb-btn">Tm и Ta</button>
        </div>

        <div class="toolbar-group">
          <button @click="printBlank" class="tb-btn" :disabled="labelMismatch">Печать</button>
          <label for="stock-mode"><strong>Склад</strong></label>
          <select id="stock-mode" v-model="stockMode" class="tb-select" :disabled="saving" @change="expenseId = null; saveMessage = ''">
            <option value="auto">Из расчёта</option>
            <option value="log">По журналу</option>
            <option value="none">Без списания</option>
          </select>
          <button v-if="stockMode === 'none'" @click="saveAssay()" :disabled="!canSave || saving" class="tb-btn tb-btn-save">
            Сохранить в папку автора (.xlsx)
          </button>
        </div>
      </div>

      <FormStock v-if="stockMode === 'auto'" :get-form="formPayload" :source="stockSource" :ready="canSave"
                 :saving="saving" :receipt="receipt" @issue="saveAssay(null, $event)" @restart="receipt = null; saveMessage = ''" />
      <ExpenseChoice v-if="stockMode === 'log'" v-model:work-id="expenseId" :saving="saving" :ready="canSave" @issue="saveAssay" />
      <div v-if="saveMessage" class="save-banner" role="status" :class="{ 'save-error': saveMessage.startsWith('❌') }">
        {{ saveMessage }} <a v-if="download" :href="download" download>Скачать XLSX</a>
      </div>
    </div>

    <!-- Выдвижной блок калькулятора Ta и градиента C1000 / Eppendorf (скрывается при печати) -->
    <div v-if="showTaCalc" class="ta-drawer no-print">
      <div class="mode-bar">
        <strong>Температура плавления (Tm) и температура отжига (Ta)</strong>
        <button class="tb-btn" @click="showTaCalc = false">Скрыть</button>
      </div>
      <p>Оценка Tm относится к каждому праймеру отдельно. В бланк вносится Ta из вашего документа.
        Поправки для конкретных полимераз лаборатории не подтверждены.</p>
      <div class="ta-grid" @input="taResult = null">
        <div>
          <label for="tm-f">Праймер F (5'→3')</label>
          <input id="tm-f" v-model="taForm.forward" />
        </div>
        <div>
          <label for="tm-r">Праймер R (5'→3')</label>
          <input id="tm-r" v-model="taForm.reverse" />
        </div>
      </div>
      <button :disabled="!taForm.forward || !taForm.reverse" @click="showMeltingEstimate" class="tb-btn tb-btn-active">Показать оценку Tm</button>
      <div v-if="taResult" class="ta-result">
        <strong>Tm праймера F</strong> {{ taResult.pair.forward.tm_c }} °C ·
        <strong>Tm праймера R</strong> {{ taResult.pair.reverse.tm_c }} °C
      </div>
    </div>

    <div class="no-print">
      <ContextualTips module="assays" />
    </div>

    <div class="toolbar no-print">
      <div class="form-details">
        <label>Название буфера<input v-model.trim="bufferName" list="brands" maxlength="160" placeholder="Марка или своё название" /></label>
        <label>Маркировка буфера
          <select v-model="bufferLabel">
            <option value="">Не указана</option>
            <option>5×</option><option>10×</option>
          </select>
        </label>
        <label>Название dNTPs<input v-model.trim="dntpName" list="brands" maxlength="160" placeholder="Марка или своё название" /></label>
        <datalist id="brands"><option v-for="brand in brands" :key="brand" :value="brand" /></datalist>
        <label>Прибор для бланка
          <select v-model="setupForm.instrument_id" @change="axis = ''">
            <option :value="null">Без отметки</option>
            <option v-for="item in thermocyclers" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
        </label>
        <label v-if="instrument?.code === 'EPP-NEW'">Обозначение оси
          <select v-model="axis"><option value="">Не указано</option><option>1–12</option><option>A–H</option></select>
        </label>
      </div>
      <p v-if="labelMismatch" class="label-warning" role="alert">Маркировка не совпадает с данными строки буфера. Сверьте запись перед печатью и сохранением.</p>
      <small v-else>Маркировка и ось сохраняются как подписи. Они не меняют расчёт. Бронь оформляется отдельно.</small>
    </div>
    <div class="vniir-sheet">
      <div class="sheet-header">
        <div class="sheet-org">ВИР им. Н.И. Вавилова</div>
        <div class="sheet-date-box">
          <span class="date-label">Дата</span>
          <input v-model="blankDate" type="date" :max="today" aria-label="Дата постановки" class="cell-yellow cell-center cell-bold date-input" />
        </div>
      </div>

      <p v-if="documents.pcr" class="paper-reference">
        {{ documents.pcr.crop || 'Без культуры' }} · {{ documents.pcr.marker }} · {{ documents.pcr.title }} · версия {{ documents.pcr.version }}
      </p>
      <p v-if="instrument">Прибор · {{ instrument.name }} {{ axis }}</p>
      <!-- 1. Блоки образцов (6 строк + Дополнительно) -->
      <table class="blocks-table">
        <tbody>
          <tr v-for="(blk, idx) in setupForm.blocks_json" :key="idx">
            <td class="lbl-col">Блок:</td>
            <td class="plate-col">
              <input v-model="blk.plate" class="cell-yellow cell-bold" />
            </td>
            <td class="gap-col"></td>
            <td class="strips-col">
              <input v-model="blk.strips" class="cell-yellow cell-bold" />
            </td>
            <td class="gap-col-sm"></td>
            <td class="rxn-col">
              <input v-model.number="blk.rxn" type="number" min="0" class="cell-yellow cell-right cell-bold" />
            </td>
          </tr>
          <tr>
            <td class="lbl-col">Дополнительно</td>
            <td colspan="4"></td>
            <td class="rxn-col">
              <input v-model.number="setupForm.extra_rxn" type="number" min="0" class="cell-yellow cell-right cell-bold" />
            </td>
          </tr>
        </tbody>
      </table>

      <!-- 2. Таблица PCR-Setup (Mastermix) -->
      <div class="pcr-table-wrap">
        <table class="pcr-table">
          <thead>
            <tr class="pcr-head-top">
              <th class="col-name italic-bold">PCR-Setup</th>
              <th class="col-stock stock-blue">[Stock]</th>
              <th class="col-final">[Final]</th>
              <th class="col-1rxn cell-right">{{ formatNum(setupForm.reaction_volume_ul, 0) }}</th>
              <th class="col-unit italic">µL</th>
              <th class="col-total cell-right">{{ totalRxn }}</th>
              <th class="col-tube italic" style="text-align: left; padding-left: 6px;">rxn</th>
              <th rowspan="2" class="check-heading">Внесено</th>
            </tr>
            <tr class="pcr-head-sub">
              <td colspan="4" class="no-border"></td>
              <td colspan="2" class="split-label">Делить на пробирки:</td>
              <td class="split-val-cell">
                <input v-model.number="setupForm.split_tubes" type="number" min="1" class="split-input" />
                <span class="split-suffix">проб.</span>
              </td>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, idx) in computedRows" :key="idx">
              <td class="cell-border italic-bold">
                <input v-model="setupForm.components[idx].name" class="name-input italic-bold" />
                <small v-if="idx === 0 || idx === 2" class="brand">{{ idx === 0 ? bufferInfo : dntpName }}</small>
              </td>
              <td class="cell-border" :class="{ 'cell-stock-bg': row.unit_mode !== 'water' }">
                <div v-if="row.unit_mode !== 'water'" class="num-inline">
                  <input
                    v-model.number="setupForm.components[idx].stock_conc"
                    type="number"
                    step="0.5"
                    class="num-input stock-blue"
                  />
                  <span v-if="row.unit_mode === 'x'" class="stock-blue">x</span>
                </div>
              </td>
              <td class="cell-border">
                <div v-if="row.unit_mode !== 'water'" class="num-inline">
                  <input
                    v-model.number="setupForm.components[idx].final_conc"
                    type="number"
                    step="0.05"
                    class="num-input"
                  />
                  <span v-if="row.unit_mode === 'x'">x</span>
                </div>
              </td>
              <td
                class="cell-border cell-right"
                :class="{ 'err-text': row.volume_per_rxn_ul < 0 }"
              >
                {{ formatNum(row.volume_per_rxn_ul, 2) }}
              </td>
              <td class="cell-border italic cell-center">µL</td>
              <td class="cell-border cell-right">{{ formatNum(row.total_volume_ul, 2) }}</td>
              <td class="cell-border cell-grey cell-right">{{ formatNum(row.per_tube_volume_ul, 2) }}</td>
              <td class="cell-border cell-center"><span class="paper-check"></span></td>
            </tr>
            <tr class="total-row">
              <td class="cell-border-bold">Итого Mastermix</td>
              <td class="cell-border-bold"></td>
              <td class="cell-border-bold"></td>
              <td class="cell-border-bold cell-right">{{ formatNum(totalPerRxnSum, 2) }}</td>
              <td class="cell-border-bold italic cell-center">µL</td>
              <td class="cell-border-bold cell-right">{{ formatNum(totalMmSum, 2) }}</td>
              <td class="cell-border-bold cell-grey cell-right">{{ formatNum(totalPerTubeSum, 2) }}</td>
              <td></td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 3. Сводка объёмов (Mastermix / ДНК / Конечный объем) -->
      <div class="volume-summary-wrap">
        <table class="volume-summary">
          <tbody>
            <tr>
              <td class="vs-label">Mastermix</td>
              <td class="vs-val cell-border cell-right">{{ formatNum(mastermixPerRxn, 1) }}</td>
              <td class="vs-unit italic">µL</td>
            </tr>
            <tr>
              <td class="vs-label">
                ДНК (<input v-model.number="setupForm.dna_conc_ng_ul" type="number" class="inline-conc" /> ng/µL)
              </td>
              <td class="vs-val cell-border">
                <input v-model.number="setupForm.dna_volume_ul" type="number" step="0.5" class="cell-yellow cell-right cell-bold" />
              </td>
              <td class="vs-unit italic">µL</td>
            </tr>
            <tr class="vs-final-row">
              <td class="vs-label">Конечный объем</td>
              <td class="vs-val cell-border">
                <input v-model.number="setupForm.reaction_volume_ul" type="number" step="1" class="cell-yellow cell-right cell-bold" />
              </td>
              <td class="vs-unit italic-bold">µL</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="segmented no-print" role="group" aria-label="Поля бланка">
        <button :aria-pressed="detailTab === 'primers'" @click="detailTab = 'primers'">Праймеры</button>
        <button :aria-pressed="detailTab === 'program'" @click="detailTab = 'program'">Программа</button>
      </div>
      <div class="bottom-grid">
        <div :class="{ 'inactive-tab': detailTab !== 'primers' }">
          <label class="field-row" v-for="(key, idx) in primerFields" :key="key">
            <span class="field-lbl">Праймер {{ idx + 1 }}</span>
            <input v-model="setupForm[key]" maxlength="160" class="cell-yellow cell-center field-box" />
          </label>
        </div>
        <div :class="{ 'inactive-tab': detailTab !== 'program' }">
          <label class="field-row">
            <span class="field-lbl">Ta, °C</span>
            <input v-model="annealingText" type="number" step="any" class="cell-yellow cell-center field-box" />
          </label>
          <label class="field-row" v-for="i in [1, 2]" :key="i">
            <span class="field-lbl">Программа {{ i }}</span>
            <input v-model="setupForm['program_' + i]" maxlength="120" class="cell-yellow cell-center field-box" />
          </label>
        </div>
      </div>
      <div class="remarks-row">
        <span class="remarks-lbl">Примечание</span>
        <textarea v-model="setupForm.program_notes" rows="3" maxlength="2000" class="remarks-box no-print"></textarea>
        <span class="note-on-paper">{{ setupForm.program_notes }}</span>
      </div>

      <!-- 6. Work Carried Out By -->
      <div class="author-row">
        <span class="author-lbl">Исполнитель</span>
        <input :value="authorSign" readonly class="cell-yellow cell-center cell-bold author-box" />
      </div>
    </div>

    </section>

    <p v-if="historyWarning" role="status" class="no-print">{{ historyWarning }}</p>
    <div class="history-card no-print" v-if="assays.length">
      <h3 style="margin-top: 0;">Последние бланки ({{ assays.length }})</h3>
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>Дата</th>
            <th>Бланк и версия</th>
            <th>Проб</th>
            <th>Исполнитель</th>
            <th>Амплификатор</th>
            <th>Файл в папке автора</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="a in assays" :key="a.id">
            <td>#{{ a.id }}</td>
            <td>{{ a.actual_day }}</td>
            <td><strong>{{ a.title }}</strong> · {{ modes[a.assay_type] || a.assay_type_label }}
              <div v-if="a.document">{{ a.document.crop || 'Без культуры' }} · {{ a.document.marker }} · {{ a.document.version }}</div>
              <div v-if="a.program_1 !== '—'">{{ a.program_1 }}</div>
            </td>
            <td>{{ a.samples_count }}</td>
            <td>{{ a.actor }}</td>
            <td>{{ a.instrument }}</td>
            <td>
              <a v-if="a.download" :href="a.download" download>Скачать XLSX</a><span v-else>—</span>
              <div v-if="a.expense">
                <router-link :to="{ name: 'worklog', query: { expense: a.expense.worklog } }">
                  Журнал №{{ a.expense.worklog }} · {{ a.expense.status === 'posted' ? 'Списано' : 'На подтверждении' }}
                </router-link>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, defineAsyncComponent } from 'vue'
import { fetchApi, postApi } from '../../services/api'
import ContextualTips from '../../components/ContextualTips.vue'
import ProtocolPicker from './ProtocolPicker.vue'
import RestrictionRecord from './RestrictionRecord.vue'
import FormStock from './FormStock.vue'
const ExpenseChoice = defineAsyncComponent(() => import('./ExpenseChoice.vue'))

const stockMode = ref('auto')
const receipt = ref(null)
const stockSource = computed(() => JSON.stringify(computedRows.value.map(row => [row.name || '', row.total_volume_ul])))
const assays = ref([])
const expenseId = ref(null)
const presets = ref([])
const thermocyclers = ref([])
const selectedPresetKey = ref('')
const primerMode = ref(2)
const showTaCalc = ref(false)
const taResult = ref(null)
const saveMessage = ref('')
const saving = ref(false)

const today = ref('')
const blankDate = ref('')
const annealingText = ref('')
const authorSign = ref('')
const modes = { pcr: 'ПЦР', restriction: 'Рестрикция' }
const kind = ref('pcr')
const documents = reactive({ pcr: null, restriction: null })
const detailTab = ref('primers')
const primerFields = ['forward_primer_seq', 'reverse_primer_seq', 'primer_3_seq', 'primer_4_seq']
const brands = ['Синтол', 'Диалат', 'Евроген', 'Биолабмикс', 'Биолабмикс NEST']
const bufferName = ref('')
const dntpName = ref('')
const bufferLabel = ref('')
const labelMismatch = computed(() => bufferLabel.value !== '' &&
  bufferLabel.value !== String(setupForm.components[0].stock_conc) + '×')
const canSave = computed(() => balanceOk.value && !labelMismatch.value)
const bufferInfo = computed(() => [bufferName.value, labelMismatch.value ? '' : bufferLabel.value].filter(Boolean).join(' · '))
const axis = ref('')
const instrument = computed(() => thermocyclers.value.find(i => i.id === setupForm.instrument_id))
const offerBooking = ref(false)
const bookingId = ref(null)
function bookingLink(section) {
  const purpose = bookingId.value ? 'Бланк №' + bookingId.value : undefined
  return { name: 'equipment', query: { section, book: '1', purpose } }
}
const download = ref(null)
const historyWarning = ref('')

const taForm = reactive({
  forward: '',
  reverse: ''
})

function makeComponents(mode = 2) {
  const list = [
    { name: 'Буфер (x)', reagent_hint: '10x или 5x', unit_mode: 'x', stock_conc: 10, final_conc: 1 },
    { name: 'MgCl2 (mM)', reagent_hint: '25 или 50 mM', unit_mode: 'mM', stock_conc: 25, final_conc: 2.5 },
    { name: 'dNTPs (mM)', reagent_hint: '10 mM', unit_mode: 'mM', stock_conc: 10, final_conc: 0.4 },
    { name: 'Праймер_F (µM)', reagent_hint: '100 µM', unit_mode: 'uM', stock_conc: 100, final_conc: 0.5 },
    { name: mode === 3 ? 'Праймер_R1 (µM)' : 'Праймер_R (µM)', reagent_hint: '100 µM', unit_mode: 'uM', stock_conc: 100, final_conc: 0.5 }
  ]
  if (mode === 3) {
    list.push({ name: 'Праймер_R2 (µM)', reagent_hint: '100 µM', unit_mode: 'uM', stock_conc: 100, final_conc: 0.5 })
  }
  list.push(
    { name: 'H2O', reagent_hint: 'milli-Q', unit_mode: 'water', stock_conc: 0, final_conc: 0 },
    { name: 'Taq-Полимераза (U/µL)', reagent_hint: '5 U/µL', unit_mode: 'U', stock_conc: 5, final_conc: 0.75 }
  )
  return list
}

const setupForm = reactive({
  assay_type: 'pcr',
  title: 'Планшет 1',
  protocol_preset: '',
  instrument_id: null,
  reaction_volume_ul: 20,
  dna_volume_ul: 4,
  dna_conc_ng_ul: 10,
  split_tubes: 3,
  extra_rxn: 3,
  forward_primer_seq: '',
  reverse_primer_seq: '',
  primer_3_seq: '',
  primer_4_seq: '',
  program_1: '',
  program_2: '',
  program_notes: '',
  blocks_json: [
    { plate: 'Планшет 1', strips: '1--6', rxn: 32 },
    { plate: '', strips: '', rxn: null },
    { plate: '', strips: '', rxn: null },
    { plate: '', strips: '', rxn: null },
    { plate: '', strips: '', rxn: null },
    { plate: '', strips: '', rxn: null }
  ],
  components: makeComponents(2)
})

const totalRxn = computed(() => {
  const sumBlocks = setupForm.blocks_json.reduce((acc, b) => acc + Number(b.rxn || 0), 0)
  return sumBlocks + Number(setupForm.extra_rxn || 0)
})

const mastermixPerRxn = computed(() => {
  return Number((Number(setupForm.reaction_volume_ul || 0) - Number(setupForm.dna_volume_ul || 0)).toFixed(4))
})

const computedRows = computed(() => {
  const vRxn = Number(setupForm.reaction_volume_ul || 0)
  const vMm = mastermixPerRxn.value
  const nRxn = totalRxn.value
  const tubes = Math.max(Number(setupForm.split_tubes || 1), 1)

  let nonWaterSum = 0
  const temp = setupForm.components.map((c) => {
    let vol1 = 0
    const stock = Number(c.stock_conc || 0)
    const fin = Number(c.final_conc || 0)
    if (c.unit_mode === 'x' || c.unit_mode === 'mM' || c.unit_mode === 'uM') {
      vol1 = stock > 0 ? (fin * vRxn) / stock : 0
      nonWaterSum += vol1
    } else if (c.unit_mode === 'U') {
      vol1 = stock > 0 ? fin / stock : 0
      nonWaterSum += vol1
    }
    return { ...c, volume_per_rxn_ul: vol1 }
  })

  return temp.map((row) => {
    const vol1 = row.unit_mode === 'water' ? (vMm - nonWaterSum) : row.volume_per_rxn_ul
    const totalVol = vol1 * nRxn
    const perTube = totalVol / tubes
    return { ...row, volume_per_rxn_ul: vol1, total_volume_ul: totalVol, per_tube_volume_ul: perTube }
  })
})

const balanceOk = computed(() => {
  const water = computedRows.value.find(r => r.unit_mode === 'water')
  return water ? water.volume_per_rxn_ul >= -0.0001 : true
})

const totalPerRxnSum = computed(() => computedRows.value.reduce((s, r) => s + r.volume_per_rxn_ul, 0))
const totalMmSum = computed(() => computedRows.value.reduce((s, r) => s + r.total_volume_ul, 0))
const totalPerTubeSum = computed(() => computedRows.value.reduce((s, r) => s + r.per_tube_volume_ul, 0))

function formatNum(val, decimals = 2) {
  const num = Number(val || 0)
  return num.toFixed(decimals).replace('.', ',')
}

function setPrimerMode(mode) {
  if (primerMode.value === mode) return
  selectedPresetKey.value = setupForm.protocol_preset = ''
  primerMode.value = mode
  setupForm.components = makeComponents(mode)
}

function applyPreset() {
  const p = presets.value.find(item => item.key === selectedPresetKey.value)
  if (!p) {
    setupForm.protocol_preset = ''
    return
  }
  bufferName.value = dntpName.value = bufferLabel.value = ''
  const mode = p.primers_count >= 3 ? 3 : 2
  primerMode.value = mode
  setupForm.protocol_preset = p.title
  setupForm.reaction_volume_ul = p.reaction_volume_ul
  setupForm.dna_volume_ul = p.dna_volume_ul
  const comps = makeComponents(mode)
  comps[0].name = p.buffer_hint
  comps[0].stock_conc = p.buffer_stock
  comps[0].final_conc = p.buffer_final
  comps[1].stock_conc = p.mg_stock
  comps[1].final_conc = p.mg_final
  comps[2].stock_conc = p.dntp_stock
  comps[2].final_conc = p.dntp_final
  setupForm.components = comps
}

async function showMeltingEstimate() {
  try {
    taResult.value = await postApi('/api/assays/calc-ta/', taForm)
  } catch (error) {
    taResult.value = null
    saveMessage.value = `❌ ${error.message}`
  }
}

function printBlank() {
  bookingId.value = null
  window.print()
  offerBooking.value = true
}

async function afterRecord(id) {
  bookingId.value = id
  offerBooking.value = true
  try {
    await loadHistory(true)
  } catch {
    // Копия уже сохранена и доступна для скачивания в самой форме.
    historyWarning.value = 'История не обновилась. Обновите страницу для проверки записи.'
  }
}

function formPayload() {
  const firstPlate = setupForm.blocks_json.find(b => b.plate)?.plate || setupForm.forward_primer_seq || 'ПЦР'
  const components = setupForm.components.map(c => ({ ...c }))
  components[0].reagent_hint = bufferInfo.value
  components[2].reagent_hint = dntpName.value
  return {
    ...setupForm, components, title: firstPlate,
    document_id: documents.pcr?.id, actual_day: blankDate.value || undefined,
    axis_label: axis.value, annealing_temp_c: annealingText.value === '' ? null : annealingText.value
  }
}

async function saveAssay(expense = null, formStock = null) {
  if (!canSave.value || saving.value || (expense?.worklog ?? null) !== expenseId.value || (formStock && receipt.value)) return
  saveMessage.value = 'Сохраняем бланк ВИР...'
  download.value = null
  const payload = formPayload()
  saving.value = true
  try {
    if (formStock) payload.form_stock = formStock
    if (expense) payload.expense = expense
    const data = await postApi('/api/assays/', payload)
    if (formStock) receipt.value = data.expense
    saveMessage.value = 'Бланк сохранён в папке автора.'
    download.value = data.download
    bookingId.value = data.id
    offerBooking.value = true
    if (data.expense) {
      expenseId.value = null
      saveMessage.value += data.expense.posted ? ' · Расход списан со склада.' : ' · Заявка ждёт подтверждения.'
    }
    try {
      await loadHistory(true)
    } catch {
      saveMessage.value += ' История не обновилась. Обновите страницу для проверки записи.'
    }
  } catch (error) {
    saveMessage.value = `❌ ${error.message}`
  } finally {
    saving.value = false
  }
}

async function loadHistory(silent = false) {
  const data = await fetchApi('/api/assays/?history=1', { silent })
  historyWarning.value = ''
  assays.value = data.assays || []
}

async function loadAll() {
  try {
    const [pData] = await Promise.all([
      fetchApi('/api/assays/presets/'),
      loadHistory()
    ])
    presets.value = pData.presets || []
    thermocyclers.value = pData.thermocyclers || []
    today.value = blankDate.value = pData.today
    authorSign.value = pData.author
  } catch (e) {
    console.warn(e)
  }
}

onMounted(loadAll)
</script>

<style scoped>
.mode-bar, .booking-offer { display:flex; flex-wrap:wrap; align-items:center; gap:12px; margin-bottom:16px; }
.mode-bar { justify-content:space-between; }
.mode-bar h1 { margin:0; }
.segmented { display:inline-flex; gap:4px; background:#e9f1f3; border-radius:12px; padding:4px; }
.segmented button { border:0; background:transparent; color:#385064; padding:10px 18px; font-size:14px; border-radius:9px; font-weight:650; cursor:pointer; }
.segmented button[aria-pressed=true] { background:#006f66; color:white; }
.booking-offer { padding:14px; background:#d9f6ec; color:#09574f; border-radius:10px; }
.booking-offer a { color:inherit; }
.form-details { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(185px,100%),1fr)); gap:12px; margin-bottom:10px; }
.form-details label { display:grid; min-width:0; gap:6px; font-weight:600; font-size:13px; }
.form-details input, .form-details select { min-width:0; color:inherit; background:white; padding:9px; border:1px solid #bfced9; border-radius:7px; }
.form-details + small { color:#526478; }
.check-heading { width:52px; font-size:12px; }
.paper-check { display:inline-block; width:12px; height:12px; border:1.5px solid #111; vertical-align:middle; }
.brand { display:block; font-size:12px; text-align:left; overflow-wrap:anywhere; }
.paper-reference { overflow-wrap:anywhere; }
.toolbar-group, .tb-select, .field-box { min-width:0; max-width:100%; }
.note-on-paper { display:none; }
.label-warning { color:#9b341c; background:#fff0dd; padding:10px; border-radius:8px; margin:4px 0; font-size:14px; }
@media screen {
  .inactive-tab { display:none; }
  .vniir-sheet, .history-card { overflow-x:auto; }
  .pcr-table, .blocks-table { min-width:700px; }
  .pcr-table-wrap { margin-left:clamp(0px, 100% - 810px, 115px) !important; }
  .sheet-header { flex-wrap:wrap; gap:10px; }
}
@media print {
  .bottom-grid { grid-template-columns:repeat(2,minmax(0,1fr)) !important; }
  .note-on-paper { display:block; white-space:pre-wrap; overflow-wrap:anywhere; }
  .field-lbl { width:88px !important; }
  .pcr-table-wrap { margin-left:0 !important; }
  .pcr-table { margin-inline:auto; table-layout:fixed; }
  .pcr-table td, .pcr-table th { padding:2px !important; }
  .vniir-sheet input { min-width:0; max-width:100%; }
  .blocks-table { table-layout:fixed; width:100% !important; }
  .sheet-header, .bottom-grid, .remarks-row, .author-row { break-inside:avoid; }
  .cell-yellow { background:white !important; }
  .brand { white-space:normal; }
}
.vniir-page {
  max-width: 1020px;
  margin: 0 auto;
}

/* Панель инструментов */
.toolbar {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 12px 14px;
  margin-bottom: 14px;
}
.toolbar-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.toolbar-group {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.tb-select {
  padding: 6px 8px;
  border: 1px solid #94a3b8;
  border-radius: 5px;
  font-size: 13px;
}
.tb-btn {
  padding: 6px 12px;
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  border-radius: 5px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
}
.tb-btn-active {
  background: #0f172a;
  color: #ffffff;
  border-color: #0f172a;
}
.tb-btn-save {
  background: #059669;
  color: #ffffff;
  border-color: #059669;
}
.tb-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.save-banner {
  margin-top: 8px;
  padding: 6px 10px;
  background: #ecfdf5;
  color: #065f46;
  border-radius: 5px;
  font-size: 13px;
}
.save-error {
  background: #fef2f2;
  color: #b91c1c;
}

/* Калькулятор Ta */
.ta-drawer {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 14px;
  margin-bottom: 14px;
}
.ta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 8px;
}
.ta-grid label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  margin-bottom: 3px;
}
.ta-grid input, .ta-grid select {
  width: 100%;
  padding: 6px;
  box-sizing: border-box;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
}
.ta-result {
  margin-top: 10px;
  padding: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  font-size: 13px;
}
.grad-zones {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(85px, 1fr));
  gap: 5px;
  margin-top: 8px;
}
.grad-cell {
  background: #fff;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  padding: 5px;
  text-align: center;
}

/* ==================== САМ БЛАНК ВИР (СТИЛЬ EXCEL / БУМАГА) ==================== */
.vniir-sheet {
  background: #ffffff;
  color: #000000;
  font-family: "Times New Roman", Times, Georgia, serif;
  font-size: 14px;
  padding: 24px 28px 30px;
  border: 1px solid #94a3b8;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
}

.sheet-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 2.5px solid #000000;
  padding-bottom: 6px;
  margin-bottom: 10px;
}
.sheet-org {
  flex: 1;
  text-align: center;
  font-size: 17px;
  font-weight: 700;
}
.sheet-date-box {
  display: flex;
  align-items: center;
  gap: 8px;
}
.date-label {
  font-weight: 700;
}
.date-input {
  width: 155px;
  border: 1px solid #000 !important;
  padding: 3px 6px;
}

/* Общие классы ячеек */
.cell-yellow {
  background: #ffff99;
  border: 1px solid #000000;
  font-family: inherit;
  font-size: 14px;
  color: #000000;
  padding: 2px 6px;
  box-sizing: border-box;
  width: 100%;
  outline: none;
}
.cell-yellow:focus {
  background: #fef08a;
  box-shadow: inset 0 0 0 1px #0284c7;
}
.cell-grey {
  background: #d9d9d9 !important;
}
.cell-stock-bg {
  background: #e6f2ff;
}
.stock-blue {
  color: #0055a5 !important;
  font-weight: 700;
}
.cell-bold { font-weight: 700; }
.italic { font-style: italic; }
.italic-bold { font-style: italic; font-weight: 700; }
.cell-right { text-align: right; }
.cell-center { text-align: center; }
.err-text { color: #dc2626; font-weight: 700; }

/* Таблица блоков */
.blocks-table {
  width: 72%;
  border-collapse: collapse;
  margin-bottom: 8px;
  background: transparent;
}
.blocks-table td {
  border: none;
  padding: 2px 0;
  vertical-align: middle;
}
.lbl-col {
  width: 115px;
  font-weight: 700;
  font-size: 13px;
}
.plate-col { width: 220px; }
.gap-col { width: 32px; }
.strips-col { width: 105px; }
.gap-col-sm { width: 22px; }
.rxn-col { width: 78px; }

/* Таблица Mastermix */
.pcr-table-wrap {
  margin-left: 115px;
  margin-bottom: 18px;
}
.pcr-table {
  width: 100%;
  max-width: 680px;
  border-collapse: collapse;
  background: #ffffff;
}
.pcr-table th, .pcr-table td {
  padding: 3px 6px;
  font-size: 13.5px;
  border-bottom: none;
}
.pcr-head-top th {
  background: #ffffff;
  color: #000000;
  border-bottom: 2px solid #000000;
  font-weight: 700;
  padding-bottom: 4px;
}
.col-name { width: 220px; text-align: left; }
.col-stock { width: 70px; text-align: center; }
.col-final { width: 70px; text-align: center; }
.col-1rxn { width: 75px; }
.col-unit { width: 34px; text-align: center; }
.col-total { width: 95px; }
.col-tube { width: 95px; }

.pcr-head-sub td {
  padding-top: 2px;
  padding-bottom: 4px;
  background: #ffffff;
}
.split-label {
  text-align: right;
  font-size: 11.5px;
  font-weight: 700;
  white-space: nowrap;
}
.split-val-cell {
  border: 1.5px solid #000000;
  background: #e6f2ff;
  text-align: right;
  white-space: nowrap;
}
.split-input {
  width: 34px;
  border: none;
  background: transparent;
  text-align: right;
  font-family: inherit;
  font-size: 13px;
  font-weight: 700;
  color: #0055a5;
  outline: none;
}
.split-suffix {
  color: #0055a5;
  font-weight: 700;
  font-size: 12.5px;
  margin-left: 2px;
}

.cell-border {
  border: 1px solid #000000;
}
.cell-border-bold {
  border: 1.5px solid #000000;
  border-top: 2px solid #000000;
  font-weight: 700;
}
.name-input {
  width: 100%;
  border: none;
  background: transparent;
  font-family: inherit;
  font-size: 13.5px;
  outline: none;
}
.num-inline {
  display: flex;
  align-items: center;
  justify-content: flex-end;
}
.num-input {
  width: 52px;
  border: none;
  background: transparent;
  text-align: right;
  font-family: inherit;
  font-size: 13.5px;
  outline: none;
}

/* Блок сводки объёмов */
.volume-summary-wrap {
  display: flex;
  justify-content: center;
  margin: 12px 0 18px 80px;
}
.volume-summary {
  width: 310px;
  border-collapse: collapse;
  background: transparent;
}
.volume-summary td {
  padding: 2px 6px;
  border: none;
}
.vs-label {
  font-weight: 700;
  text-align: left;
  width: 170px;
}
.vs-val {
  width: 85px;
  border: 1px solid #000 !important;
  padding: 0 !important;
}
.vs-val.cell-right {
  padding: 2px 6px !important;
}
.vs-val input {
  border: none !important;
}
.vs-unit {
  width: 36px;
  text-align: left;
}
.vs-final-row td {
  border-top: 2px solid #000000 !important;
}
.inline-conc {
  width: 34px;
  border: none;
  border-bottom: 1px dotted #000;
  text-align: center;
  font-family: inherit;
  font-weight: 700;
  font-size: 13px;
}

/* Праймеры и программы */
.bottom-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  margin-top: 16px;
  gap: 28px;
  margin-bottom: 16px;
}
.field-row {
  display: flex;
  align-items: center;
  margin-bottom: 7px;
}
.field-lbl {
  width: 125px;
  font-weight: 700;
  font-size: 13.5px;
  flex-shrink: 0;
}
.field-box {
  flex: 1;
}

.remarks-row {
  display: flex;
  align-items: flex-start;
  margin-bottom: 14px;
}
.remarks-lbl {
  width: 125px;
  font-size: 13.5px;
  padding-top: 4px;
  flex-shrink: 0;
}
.remarks-box {
  flex: 1;
  border: 2px solid #000000;
  padding: 6px 8px;
  font-family: inherit;
  font-size: 13.5px;
  resize: vertical;
  outline: none;
}

.author-row {
  display: flex;
  align-items: center;
}
.author-lbl {
  width: 155px;
  font-weight: 700;
  font-size: 13.5px;
  flex-shrink: 0;
}
.author-box {
  width: 360px;
}

/* История сохранений */
.history-card {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 16px;
  margin-top: 20px;
}

/* Стили печати (остаётся только чистый бланк ВИР на листе A4) */
@media print {
  .no-print {
    display: none !important;
  }
  .vniir-sheet {
    border: none;
    box-shadow: none;
    padding: 0;
  }
}
</style>
