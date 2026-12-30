<template>
  <div class="passport">
    <header class="p-row p-top">
      <router-link :to="back" class="p-code">{{ back.path === '/natcenter' ? '← Наццентр' : '← К реестру' }}</router-link>
      <button class="p-btn p-print" v-if="sample && tab === 'overview'" @click="print">Печать паспорта</button>
    </header>
    <p v-if="error" class="card error" role="alert">{{ error }} <button class="p-btn" @click="load()">Обновить</button></p>
    <p v-if="busy && !sample && !intake" role="status">Открываем паспорт…</p>
    <template v-if="sample || intake">
      <header class="p-hero">
        <div>
          <span class="p-eyebrow">{{ sample ? 'Электронный паспорт' : 'Карточка Наццентра' }}</span>
          <h1>{{ sample?.code || intake.code }}</h1>
          <div>{{ [sample?.kind, mainBatch?.crop || sample?.species, mainBatch?.variety].filter(Boolean).join(' · ') }}</div>
        </div>
        <div class="p-ident">
          <span>Кат. № ВИР</span>
          <strong>{{ catalogNumber || 'Не указан' }}</strong>
          <router-link v-if="catalogNumber" class="p-code"
                       :to="{path:'/samples', query:{vir:catalogNumber, crop:sample?.species || mainBatch?.crop}}">
            Все пробы этого номера ↗
          </router-link>
          <span>{{ sample ? sample.recipient ? 'На руках у ' + sample.recipient : sample.location || 'Место не указано' : 'Нет привязки к паспорту' }}</span>
        </div>
      </header>

      <template v-if="sample">
        <nav class="p-tabs" aria-label="Электронный паспорт">
          <button v-for="[key, label, icon] in tabs" :key="key" :aria-pressed="tab === key"
                  :class="{selected: tab === key}" @click="tab = key"><UiIcon :name="icon" />{{ label }}</button>
        </nav>
        <p v-if="sample.conflict" role="alert" class="p-warning">В карточке Наццентра и паспорте указаны разные номера ВИР. Сверьте данные с руководителем.</p>
        <div v-if="tab === 'overview'" class="p-grid">
          <div>
            <section class="card">
              <h3>Происхождение</h3>
              <dl class="p-facts">
                <template v-for="[key, value] in facts" :key="key">
                  <div v-if="value"><dt>{{ key }}</dt><dd>{{ value }}</dd></div>
                </template>
              </dl>
              <p v-if="sample.note" class="p-note">{{ sample.note }}</p>
            </section>
            <PassportPreparation :sample="sample" @changed="load()" />
            <section v-if="sample.batches.length" class="card">
              <h3>Наццентр</h3>
              <IntakeSummary v-for="row in sample.batches" :key="row.id" :row="row" />
            </section>
            <section class="card">
              <div class="p-row">
                <h3>Связанные пробы <span class="p-count">{{ sample.children.total + Number(!!sample.parent) }}</span></h3>
                <button v-if="sample.can_edit" class="p-btn" @click="dialog = 'child'">+ Производная</button>
              </div>
              <p v-if="sample.parent">Исходная проба · <router-link class="p-code" :to="link(sample.parent.id)">{{ sample.parent.code }} ↗</router-link></p>
              <p v-if="!sample.parent && !sample.children.total" class="p-muted">Исходных и производных проб пока нет.</p>
              <div class="p-links">
                <router-link v-for="child in sample.children.rows" :key="child.id" class="p-code" :to="link(child.id)">
                  {{ child.code }} · {{ child.kind }} ↗
                </router-link>
              </div>
              <PassportPager :data="sample.children" :busy="busy" @page="paginate('children', $event)" />
            </section>
            <section v-if="sample.aliquots.total" class="card">
              <h3>Аликвоты Наццентра <span class="p-count">{{ sample.aliquots.total }}</span></h3>
              <article class="p-item" v-for="a in sample.aliquots.rows" :key="a.id">
                <strong>{{ a.label }}</strong>
                <small>{{ [a.location, a.block, a.position].filter(Boolean).join(' · ') || 'Место не указано' }}</small>
              </article>
              <PassportPager :data="sample.aliquots" :busy="busy" @page="paginate('aliquots', $event)" />
            </section>
            <section v-if="sample.positions.total" class="card">
              <h3>Положение в планшетах</h3>
              <p v-for="row in sample.positions.rows" :key="row.code + row.position">{{ row.code }} · {{ row.block }} · {{ row.position }}</p>
              <PassportPager :data="sample.positions" :busy="busy" @page="paginate('positions', $event)" />
            </section>
          </div>
          <div>
            <section class="card p-result">
              <h3>Итоговое заключение</h3>
              <template v-if="sample.result">
                <span class="p-badge good">Утверждено</span>
                <p>{{ sample.result.text }}</p>
                <small>{{ sample.result.reviewer }} · {{ formatTime(sample.result.date) }}</small>
              </template>
              <p v-else class="p-muted">Утверждённого заключения пока нет.</p>
              <button class="p-code" @click="tab = 'records'">Заключения и файлы →</button>
            </section>
            <section class="card">
              <div class="p-row">
                <h3>Проекты <span class="p-count">{{ sample.projects.length }}</span></h3>
                <button v-if="sample.can_edit" class="p-btn" @click="dialog = 'project'">+ Проект</button>
              </div>
              <article class="p-item" v-for="p in sample.projects" :key="p.id">
                <strong>{{ p.title }}</strong>
                <small>{{ [p.kind, p.manager, formatTime(p.due)].filter(Boolean).join(' · ') }}</small>
              </article>
            </section>
            <section class="card">
              <h3>Задачи <span class="p-count">{{ sample.tasks.total }}</span></h3>
              <p v-if="!sample.tasks.total" class="p-muted">Нет связанных задач.</p>
              <article class="p-item" v-for="t in sample.tasks.rows" :key="t.id">
                <strong>{{ t.title }}</strong>
                <small>{{ t.owner }} · до {{ formatTime(t.due) }} · {{ t.status }}</small>
                <small v-if="t.parent">Повтор задачи №{{ t.parent }}</small>
              </article>
              <PassportPager :data="sample.tasks" :busy="busy" @page="paginate('tasks', $event)" />
            </section>
          </div>
        </div>
        <section v-else class="card p-module">
          <component :is="modules[tab]" :sample-id="sample.id" @changed="load()" />
        </section>
      </template>

      <section v-else class="card p-unlinked">
        <h3>Карточка без паспорта</h3>
        <IntakeSummary :row="intake" />
        <p v-if="!intake.catalog_number" class="p-warning">Сначала подтвердите номер ВИР в журнале Наццентра.</p>
        <template v-else-if="canLink">
          <p>Если проба уже в реестре, выберите её по серии и номеру. Один сорт может встречаться у нескольких проб.</p>
          <div class="p-actions">
            <button class="primary" @click="dialog = 'link'">Связать с паспортом</button>
            <button class="p-btn" @click="dialog = 'new'">Создать паспорт</button>
          </div>
        </template>
        <p v-else class="p-muted">Привязку к общему реестру выполняет руководитель.</p>
      </section>
      <EnrollDialog v-if="dialog" :parent="dialog === 'child' ? sample : null"
                    :project-for="dialog === 'project' ? sample : null" :batch="intake" :linking="dialog === 'link'"
                    @close="dialog = ''" @saved="saved" />
    </template>
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, ref, shallowRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import UiIcon from '../../components/UiIcon.vue'
import { fetchApi } from '../../services/api'
import { formatTime } from '../natcenter/stages'
import PassportPager from './PassportPager.vue'
import IntakeSummary from './IntakeSummary.vue'
import PassportPreparation from './PassportPreparation.vue'

const EnrollDialog = defineAsyncComponent(() => import('./EnrollDialog.vue'))
const props = defineProps({ target: String, back: Object })
const route = useRoute()
const router = useRouter()
const sample = shallowRef(null)
const intake = shallowRef(null)
const busy = ref(false)
const canLink = ref(false)
const tab = ref('overview')
const dialog = ref('')
const error = ref('')
const tabs = [
  ['overview', 'Обзор', 'samples'], ['history', 'История', 'clock'], ['custody', 'Хранение', 'warehouse'],
  ['records', 'Заключения и файлы', 'documents'], ['expenses', 'Расходы', 'worklog']
]
const modules = {
  custody: defineAsyncComponent(() => import('./PassportCustody.vue')),
  records: defineAsyncComponent(() => import('./PassportRecords.vue')),
  expenses: defineAsyncComponent(() => import('./PassportExpenses.vue')),
  history: defineAsyncComponent(() => import('./PassportHistory.vue'))
}
const mainBatch = computed(() => sample.value?.batches[0] || intake.value)
const catalogNumber = computed(() => sample.value?.vir || mainBatch.value?.catalog_number)
const facts = computed(() => {
  const s = sample.value
  return [['Культура / вид', s.species], ['Кат. № ВИР', s.vir], ['Происхождение', s.origin],
    ['Тип материала', s.kind], ['Часть растения', s.plant_part],
    ['Место отбора', s.sampling_location], ['Дата отбора', formatTime(s.sampling_date)],
    ['Получен', formatTime(s.received)]]
})
const pages = {}
const print = () => window.print()
const link = id => ({ path: '/samples', query: { ...route.query, batch: undefined, sample: id } })
let latest = 0
async function load() {
  const token = ++latest
  busy.value = true
  error.value = ''
  try {
    const data = await fetchApi('/api/passports/' + props.target + '/?' + new URLSearchParams(pages), { silent: true })
    if (token !== latest) return
    if (data.batch?.sample_id) return router.replace(link(data.batch.sample_id))
    if (data.batch) {
      intake.value = data.batch
      canLink.value = data.can_link
    } else sample.value = data
  } catch (e) {
    if (token === latest) error.value = e.message
  } finally {
    if (token === latest) busy.value = false
  }
}
function paginate(key, number) {
  pages[key] = number
  load()
}
function saved(result) {
  dialog.value = ''
  if (result.id && result.id !== sample.value?.id) router.push(link(result.id))
  else load()
}
onMounted(load)
</script>
