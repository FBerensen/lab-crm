<template>
  <div class="vniir-page">
    <!-- Панель управления над бланком (скрывается при печати) -->
    <div class="toolbar no-print">
      <div class="toolbar-row">
        <div class="toolbar-group">
          <label><strong>Пресет ВНИИР:</strong></label>
          <select v-model="selectedPresetKey" @change="applyPreset" class="tb-select">
            <option value="">— Выбрать из справочника (8 протоколов) —</option>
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
          <button @click="showTaCalc = !showTaCalc" class="tb-btn">
            🌡️ {{ showTaCalc ? 'Скрыть' : 'Калькулятор Ta и градиента' }}
          </button>
        </div>

        <div class="toolbar-group">
          <button @click="printBlank" class="tb-btn">🖨️ Печать</button>
          <label for="stock-mode"><strong>Склад</strong></label>
          <select id="stock-mode" v-model="stockMode" class="tb-select" :disabled="saving" @change="expenseId = null; saveMessage = ''">
            <option value="auto">Из расчёта</option>
            <option value="log">По журналу</option>
            <option value="none">Без списания</option>
          </select>
          <button v-if="stockMode === 'none'" @click="saveAssay()" :disabled="!balanceOk || saving" class="tb-btn tb-btn-save">
            💾 Сохранить в папку автора (.xlsx)
          </button>
        </div>
      </div>

      <FormStock v-if="stockMode === 'auto'" :get-form="formPayload" :source="stockSource" :ready="balanceOk"
                 :saving="saving" :receipt="receipt" @issue="saveAssay(null, $event)" @restart="receipt = null; saveMessage = ''" />
      <ExpenseChoice v-if="stockMode === 'log'" v-model:work-id="expenseId" :saving="saving" :ready="balanceOk" @issue="saveAssay" />
      <div v-if="saveMessage" class="save-banner" role="status" :class="{ 'save-error': saveMessage.startsWith('❌') }">
        {{ saveMessage }}
      </div>
    </div>

    <!-- Выдвижной блок калькулятора Ta и градиента C1000 / Eppendorf (скрывается при печати) -->
    <div v-if="showTaCalc" class="ta-drawer no-print">
      <div class="ta-grid">
        <div>
          <label>Праймер F (5'→3')</label>
          <input v-model="taForm.forward" placeholder="ATGCGTACGTAGCTAGCTAG" />
        </div>
        <div>
          <label>Праймер R (5'→3')</label>
          <input v-model="taForm.reverse" placeholder="CGTAGCTAGCTACGTACGTA" />
        </div>
        <div>
          <label>Полимераза</label>
          <select v-model="taForm.polymerase">
            <option value="taq">Стандартная Taq</option>
            <option value="q5">Q5 High-Fidelity</option>
            <option value="phusion">Phusion</option>
          </select>
        </div>
        <div>
          <label>Амплификатор для градиента</label>
          <select v-model="taForm.cycler_type">
            <option value="c1000">C1000-1 / C1000-2 (ряды A → H)</option>
            <option value="eppendorf">Eppendorf (колонки 1 → 12)</option>
          </select>
        </div>
      </div>
      <div style="margin-top: 8px; display: flex; gap: 8px;">
        <button @click="calcTaAndGradient" class="tb-btn tb-btn-active">Рассчитать Ta и градиент</button>
        <button v-if="taResult?.pair?.recommended_ta_c" @click="applyTaToBlank" class="tb-btn">
          ↓ Подставить Ta ({{ taResult.pair.recommended_ta_c }} °C) в бланк
        </button>
      </div>
      <div v-if="taResult" class="ta-result">
        <div>
          <strong>F:</strong> {{ taResult.pair.forward.length }} нт, GC {{ taResult.pair.forward.gc_percent }}%, Tm {{ taResult.pair.forward.tm_c }} °C &nbsp;|&nbsp;
          <strong>R:</strong> {{ taResult.pair.reverse.length }} нт, GC {{ taResult.pair.reverse.gc_percent }}%, Tm {{ taResult.pair.reverse.tm_c }} °C &nbsp;|&nbsp;
          <strong style="color: #0369a1;">Рекомендуемая Ta: {{ taResult.pair.recommended_ta_c }} °C</strong>
        </div>
        <div v-for="w in taResult.pair.warnings" :key="w" style="color: #b45309; font-size: 12px;">⚠️ {{ w }}</div>
        <div class="grad-zones">
          <div v-for="z in taResult.gradient.zones" :key="z.zone" class="grad-cell">
            <div style="font-size: 10px; color: #64748b;">{{ z.zone }}</div>
            <strong>{{ z.temp_c }} °C</strong>
          </div>
        </div>
      </div>
    </div>

    <div class="no-print">
      <ContextualTips module="assays" />
    </div>

    <!-- ======================= БЛАНК ВНИИР им. Н.И. Вавилова ======================= -->
    <div class="vniir-sheet">
      <!-- Шапка: ВНИИР им. Н.И. Вавилова | Date: [16.10.2026] -->
      <div class="sheet-header">
        <div class="sheet-org">ВНИИР им. Н.И. Вавилова</div>
        <div class="sheet-date-box">
          <span class="date-label">Date:</span>
          <input v-model="blankDate" class="cell-yellow cell-center cell-bold date-input" />
        </div>
      </div>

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
            </tr>
            <tr class="total-row">
              <td class="cell-border-bold">Итого Mastermix</td>
              <td class="cell-border-bold"></td>
              <td class="cell-border-bold"></td>
              <td class="cell-border-bold cell-right">{{ formatNum(totalPerRxnSum, 2) }}</td>
              <td class="cell-border-bold italic cell-center">µL</td>
              <td class="cell-border-bold cell-right">{{ formatNum(totalMmSum, 2) }}</td>
              <td class="cell-border-bold cell-grey cell-right">{{ formatNum(totalPerTubeSum, 2) }}</td>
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

      <!-- 4. Нижняя часть: Праймеры / Программы (слева) и Амплификаторы (справа) -->
      <div class="bottom-grid">
        <!-- Левая колонка -->
        <div class="primers-col">
          <div class="field-row">
            <span class="field-lbl">Праймер:</span>
            <input v-model="setupForm.forward_primer_seq" class="cell-yellow cell-center field-box" />
          </div>
          <div class="field-row">
            <span class="field-lbl">Праймер:</span>
            <input v-model="setupForm.reverse_primer_seq" class="cell-yellow cell-center field-box" />
          </div>
          <div class="field-row">
            <span class="field-lbl">Праймер:</span>
            <input v-model="setupForm.primer_3_seq" class="cell-yellow cell-center field-box" />
          </div>
          <div class="field-row">
            <span class="field-lbl">Праймер:</span>
            <input v-model="setupForm.primer_4_seq" class="cell-yellow cell-center field-box" />
          </div>
          <div class="field-row">
            <span class="field-lbl">Annealing Temp.:</span>
            <input v-model="annealingText" class="cell-yellow cell-center field-box" />
          </div>
          <div class="field-row">
            <span class="field-lbl">Программа-1:</span>
            <input v-model="setupForm.program_1" class="cell-yellow cell-center field-box" />
          </div>
          <div class="field-row">
            <span class="field-lbl">Программа-2:</span>
            <input v-model="setupForm.program_2" class="cell-yellow cell-center field-box" />
          </div>
        </div>

        <!-- Правая колонка: 7 амплификаторов ВНИИР с квадратными чекбоксами -->
        <div class="cyclers-col">
          <div
            v-for="(cname, idx) in cyclerList"
            :key="cname"
            class="cycler-row"
            @click="selectCycler(cname)"
          >
            <span class="cycler-prefix">{{ idx < 4 ? 'Амплификатор:' : '' }}</span>
            <span class="cycler-checkbox">
              <span v-if="selectedCyclerName === cname">✓</span>
            </span>
            <span class="cycler-name">{{ cname }}</span>
          </div>
        </div>
      </div>

      <!-- 5. Remarks -->
      <div class="remarks-row">
        <span class="remarks-lbl">Remarks:</span>
        <textarea v-model="setupForm.program_notes" rows="3" class="remarks-box"></textarea>
      </div>

      <!-- 6. Work Carried Out By -->
      <div class="author-row">
        <span class="author-lbl">Work Carried Out By:</span>
        <input v-model="authorSign" class="cell-yellow cell-center cell-bold author-box" />
      </div>
    </div>

    <!-- Журнал сохранённых постановок под бланком (скрывается при печати) -->
    <div class="history-card no-print" v-if="assays.length">
      <h3 style="margin-top: 0;">📂 Сохранённые бланки в папке автора ({{ assays.length }})</h3>
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>Дата</th>
            <th>Название / Маркер</th>
            <th>Реакций (проб.)</th>
            <th>Программа</th>
            <th>Амплификатор</th>
            <th>Файл в папке автора</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="a in assays" :key="a.id">
            <td>#{{ a.id }}</td>
            <td>{{ a.actual_day }}</td>
            <td><strong>{{ a.title }}</strong></td>
            <td>{{ a.effective_reactions }} (÷{{ a.split_tubes }})</td>
            <td>{{ a.program_1 }}</td>
            <td>{{ a.instrument }}</td>
            <td>
              <code>{{ a.journal_file_path || '—' }}</code>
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

const today = new Date()
const blankDate = ref(
  `${String(today.getDate()).padStart(2, '0')}.${String(today.getMonth() + 1).padStart(2, '0')}.${today.getFullYear()}`
)
const annealingText = ref('1. 55  2. 58  3. 60')
const authorSign = ref('A.N.')
const selectedCyclerName = ref('C1000-1')

const cyclerList = [
  'Eppendorf',
  'Eppendorf new',
  'Eppendorf new left',
  'Perkin Elmer',
  'C1000-1',
  'C1000-2',
  'Тетрада'
]

const taForm = reactive({
  forward: 'ATGCGTACGTAGCTAGCTAG',
  reverse: 'CGTAGCTAGCTACGTACGTA',
  polymerase: 'taq',
  cycler_type: 'c1000'
})

function makeComponents(mode = 2) {
  const list = [
    { name: 'Буфер RED Евроген (x)', reagent_hint: '10x или 5x', unit_mode: 'x', stock_conc: 10, final_conc: 1 },
    { name: 'MgCl2 (mM)', reagent_hint: '25 или 50 mM', unit_mode: 'mM', stock_conc: 25, final_conc: 2.5 },
    { name: 'dNTPs Евроген (mM)', reagent_hint: '10 mM', unit_mode: 'mM', stock_conc: 10, final_conc: 0.4 },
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
  forward_primer_seq: 'Yr5STS-9 / Yr5STS-10 (Yr5)',
  reverse_primer_seq: 'Xsdauw79_NF / Xsdauw79_NR',
  primer_3_seq: 'Y15K1_F2 / uhw301R',
  primer_4_seq: '',
  program_1: 'MAS454560_55_58_60',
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
  primerMode.value = mode
  setupForm.components = makeComponents(mode)
}

function selectCycler(name) {
  selectedCyclerName.value = name
  const found = thermocyclers.value.find(c => c.name.toLowerCase() === name.toLowerCase())
  setupForm.instrument_id = found ? found.id : null
}

function applyPreset() {
  const p = presets.value.find(item => item.key === selectedPresetKey.value)
  if (!p) return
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

async function calcTaAndGradient() {
  try {
    taResult.value = await postApi('/api/assays/calc-ta/', taForm)
  } catch (error) {
    taResult.value = null
    saveMessage.value = `❌ ${error.message}`
  }
}

function applyTaToBlank() {
  if (taResult.value?.pair?.recommended_ta_c) {
    annealingText.value = `${taResult.value.pair.recommended_ta_c} °C`
  }
}

function printBlank() {
  window.print()
}

function formPayload() {
  const firstPlate = setupForm.blocks_json.find(b => b.plate)?.plate || setupForm.forward_primer_seq || 'ПЦР'
  const numericTa = parseFloat(String(annealingText.value).replace(',', '.'))
  return {
    ...setupForm,
    title: firstPlate,
    annealing_temp_c: Number.isFinite(numericTa) ? numericTa : null,
    program_notes: [setupForm.program_notes, `Ta: ${annealingText.value}`, `Автор: ${authorSign.value}`]
      .filter(Boolean)
      .join(' | ')
  }
}

async function saveAssay(expense = null, formStock = null) {
  if (saving.value || (expense?.worklog ?? null) !== expenseId.value || (formStock && receipt.value)) return
  saveMessage.value = 'Сохраняем бланк ВНИИР...'
  const payload = formPayload()
  saving.value = true
  try {
    if (formStock) payload.form_stock = formStock
    if (expense) payload.expense = expense
    const data = await postApi('/api/assays/', payload)
    if (formStock) receipt.value = data.expense
    saveMessage.value = `✅ Бланк сохранён в папке автора: media/${data.journal_file_path}`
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
    selectCycler(selectedCyclerName.value)
  } catch (e) {
    console.warn(e)
  }
}

onMounted(loadAll)
</script>

<style scoped>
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

/* ==================== САМ БЛАНК ВНИИР (СТИЛЬ EXCEL / БУМАГА) ==================== */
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
  width: 130px;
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

/* Нижняя сетка: праймеры + амплификаторы */
.bottom-grid {
  display: grid;
  grid-template-columns: 1.25fr 1fr;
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

.cycler-row {
  display: flex;
  align-items: center;
  margin-bottom: 6px;
  cursor: pointer;
  user-select: none;
}
.cycler-prefix {
  width: 115px;
  font-weight: 700;
  font-size: 13.5px;
}
.cycler-checkbox {
  width: 34px;
  height: 22px;
  border: 2px solid #000000;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-right: 10px;
  font-weight: 900;
  font-size: 16px;
  background: #ffffff;
}
.cycler-name {
  font-weight: 700;
  font-size: 14px;
}

/* Remarks и подпись */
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

/* Стили печати (остаётся только чистый бланк ВНИИР на листе A4) */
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
