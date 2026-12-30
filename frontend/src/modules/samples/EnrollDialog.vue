<template>
  <StatsDialog :title="title" :subtitle="subtitle" @close="$emit('close')">
    <div class="p-form">
      <p v-if="batch" class="p-note"><strong>{{ batch.crop }} · ВИР {{ batch.catalog_number }}</strong> · {{ batch.variety }}</p>
      <template v-if="linking">
        <p>Проверьте код пробы и проект. Привязка сохранится в истории. Здесь показаны свободные паспорта с тем же номером ВИР.</p>
        <form class="p-actions" @submit.prevent="find(1)">
          <label>Серия<input v-model.trim="series" maxlength="5" placeholder="Все серии" /></label>
          <button class="p-btn" :disabled="busy">Найти</button>
        </form>
        <template v-if="matches">
          <p v-if="!matches.total" class="p-note">Нет подходящих паспортов. Проверьте серию или создайте паспорт из этой карточки.</p>
          <label v-for="s in matches.rows" :key="s.id" class="p-choice">
            <input v-model="candidate" type="radio" name="sample" :value="s" :disabled="!s.compatible || busy" />
            <span><strong>{{ s.code }} · {{ s.species || 'Вид не указан' }}</strong> · {{ s.kind }}
              <small>{{ s.project }}{{ s.compatible ? '' : ' · Проверьте культуру в паспорте' }}</small>
            </span>
          </label>
          <PassportPager :data="matches" :busy="busy" @page="find" />
        </template>
        <button class="primary" :disabled="busy || !candidate" @click="save">Подтвердить привязку</button>
      </template>
      <template v-else-if="options">
        <form v-if="newProject" @submit.prevent="createProject">
          <div class="p-fields">
            <label>Название проекта<input v-model.trim="projectTitle" required maxlength="240" /></label>
            <label>Тип проекта<select v-model="projectKind"><option v-for="kind in options.project_kinds" :key="kind">{{ kind }}</option></select></label>
          </div>
          <p>Руководителем проекта будете вы. Проект сохранится отдельно.</p>
          <div class="p-actions"><button class="primary" :disabled="busy">Создать проект</button>
            <button type="button" class="p-btn" @click="newProject = false">Назад</button></div>
        </form>
        <form v-else @submit.prevent="save">
          <div class="p-fields">
            <label>Проект
              <select v-model="project" required>
                <option disabled value="">Выберите проект</option>
                <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.title }} · {{ p.kind }}</option>
              </select>
            </label>
            <button type="button" v-if="options.can_create_project && !parent" class="p-btn" @click="newProject = true">+ Новый проект</button>
          </div>
          <p v-if="!projects.length" class="p-muted">{{ projectFor ? 'Все доступные проекты уже добавлены.' : 'Сначала создайте проект у руководителя.' }}</p>
          <template v-if="!projectFor">
            <div class="p-fields">
              <label>Серия<input v-model.trim="form.series" name="series" maxlength="5" minlength="2" required placeholder="2–5 символов" /></label>
              <label>Номер пробы<input v-model.trim="form.number" name="number" maxlength="20" required placeholder="1–150" /></label>
              <label>Тип материала<select v-model="form.kind" required>
                <option v-for="kind in options.kinds" :key="kind">{{ kind }}</option>
              </select></label>
              <label>Дата поступления<input type="date" v-model="form.received" :max="options.today" /></label>
              <template v-if="!batch && !parent">
                <label>Культура / вид<input v-model.trim="form.crop" maxlength="120" :required="!!form.vir" /></label>
                <label>Кат. № ВИР<input v-model.trim="form.vir" maxlength="80" placeholder="С ведущими нулями" /></label>
              </template>
              <label>Место отбора<input v-model.trim="form.sampling_location" maxlength="500" /></label>
              <label>Способ отбора<select v-model="form.sample_type">
                <option value="">Не указан</option><option value="genotype">Генотип</option><option value="bulk">Bulk-проба</option>
              </select></label>
              <label>Дата отбора<input type="date" v-model="form.sampling_date" :max="form.received || options.today" /></label>
            </div>
            <label v-if="!parent">Происхождение<input v-model.trim="form.origin" maxlength="2000" /></label>
            <p v-else class="p-note">Паспорт материала и номер ВИР наследуются от исходной пробы {{ parent.code }}.</p>
            <label>Примечание<textarea v-model.trim="form.note" rows="2" maxlength="2000"></textarea></label>
          </template>
          <button class="primary" :disabled="busy || !project">{{ projectFor ? 'Добавить проект' : 'Создать паспорт' }}</button>
        </form>
      </template>
      <p v-if="busy" role="status">Обрабатываем запрос…</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </div>
  </StatsDialog>
</template>
<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { fetchApi, postApi } from '../../services/api'
import StatsDialog from '../natcenter/StatsDialog.vue'
import PassportPager from './PassportPager.vue'
const props = defineProps({ batch: Object, parent: Object, projectFor: Object, linking: Boolean })
const emit = defineEmits(['close', 'saved'])
const title = computed(() => props.linking ? 'Связать с паспортом' : props.projectFor ? 'Добавить проект' :
  props.parent ? 'Производная проба' : 'Новый паспорт')
const subtitle = computed(() => props.batch?.code || props.parent?.code || props.projectFor?.code || 'Реестр образцов')
const options = ref(null)
const busy = ref(false)
const error = ref('')
const candidate = ref(null)
const matches = ref(null)
const series = ref('')
const project = ref('')
const projectTitle = ref('')
const projectKind = ref('Проект')
const newProject = ref(false)
const form = reactive({ series: '', number: '', kind: props.parent ? 'Другое' : 'Коллекционный образец',
  received: '', sampling_date: '', sampling_location: '', sample_type: '', crop: '', vir: '', origin: '', note: '' })
const projects = computed(() => {
  if (props.parent) return props.parent.projects
  return options.value.projects.filter(p => !props.projectFor?.projects.some(current => current.id === p.id))
})
async function submit(fn) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await fn() } catch (e) { error.value = e.message } finally { busy.value = false }
}
function find(page) {
  submit(async () => {
    candidate.value = matches.value = null
    const params = new URLSearchParams({ page, series: series.value })
    matches.value = await fetchApi('/api/passports/batch/' + props.batch.id + '/candidates/?' + params, { silent: true })
  })
}
function createProject() {
  submit(async () => {
    const result = await postApi('/api/passports/options/', { title: projectTitle.value, kind: projectKind.value })
    options.value.projects.push(result)
    project.value = result.id
    newProject.value = false
    projectTitle.value = ''
  })
}
function save() {
  submit(async () => {
    if (props.projectFor) {
      await postApi('/api/passports/sample/' + props.projectFor.id + '/project/', { project: project.value })
      return emit('saved', props.projectFor)
    }
    const selected = candidate.value
    const payload = props.linking ? { sample: selected.id, code: selected.code }
      : { ...form, projects: [project.value], parent: props.parent?.id }
    const b = props.batch
    if (b) Object.assign(payload, { batch: b.id, revision: b.revision, vir: b.catalog_number, crop: b.crop })
    emit('saved', await postApi('/api/passports/enroll/', payload))
  })
}
onMounted(() => {
  if (props.linking) return find(1)
  submit(async () => {
    options.value = await fetchApi('/api/passports/options/', { silent: true })
    if (projects.value.length === 1) project.value = projects.value[0].id
  })
})
</script>
