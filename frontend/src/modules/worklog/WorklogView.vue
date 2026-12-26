<template>
  <div>
    <div class="heading">
      <h1>Задачи и журнал работ</h1>
      <a v-if="plansUrl" :href="plansUrl">Планы расходников</a>
      <a v-if="addUrl" class="primary" :href="addUrl">Добавить работу</a>
    </div>

    <div class="card">
      <h3>Текущие задачи ({{ tasks.length }})</h3>
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>Задача</th>
            <th>Проект</th>
            <th>Исполнитель</th>
            <th>Проверяющий (Руководитель)</th>
            <th>Этап</th>
            <th>Состояние</th>
            <th>Срок</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="t in tasks" :key="t.id">
            <td>#{{ t.id }}</td>
            <td><strong>{{ t.title }}</strong></td>
            <td>{{ t.project }}</td>
            <td>{{ t.owner }}</td>
            <td>{{ t.reviewer }}</td>
            <td>{{ t.stage }}</td>
            <td><strong>{{ t.status }}</strong></td>
            <td>{{ t.due }}</td>
          </tr>
          <tr v-if="!tasks.length"><td colspan="8">Задачи пока не созданы</td></tr>
        </tbody>
      </table>
    </div>

    <div class="card">
      <h3>Журнал выполненных работ ({{ worklogs.length }})</h3>
      <p>Укажите план в единицах склада. В «Расходниках» можно проверить расчёт и поправить факт до списания.</p>
      <table>
        <thead>
          <tr>
            <th>Дата работы</th>
            <th>Сотрудник</th>
            <th>Расход</th>
            <th>Задача</th>
            <th>Выполненная операция</th>
            <th>Результат / Подробности</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="w in worklogs" :key="w.id">
            <td>{{ w.actual_day }}</td>
            <td>{{ w.actor }}</td>
            <td>
              <button v-if="w.expenses" type="button" @click="selected = w.id">Расходники</button>
              <span v-else>—</span>
            </td>
            <td>{{ w.task }}</td>
            <td><strong>{{ w.operation }}</strong></td>
            <td>{{ w.detail }}</td>
          </tr>
          <tr v-if="!worklogs.length"><td colspan="6">Записей журнала пока нет</td></tr>
        </tbody>
      </table>
    </div>
    <ConsumablesDialog v-if="selected" :work-id="selected" @close="closeExpense" />
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchApi } from '../../services/api'
import ConsumablesDialog from './ConsumablesDialog.vue'

const route = useRoute()
const router = useRouter()
const initial = Number(route.query.expense)
const selected = ref(Number.isSafeInteger(initial) && initial > 0 ? initial : null)
const plansUrl = ref('')
const addUrl = ref('')
function closeExpense() {
  selected.value = null
  if (route.query.expense) router.replace({ name: 'worklog' })
}
const tasks = ref([])
const worklogs = ref([])
onMounted(async () => {
  try {
    const data = await fetchApi('/api/worklog/')
    tasks.value = data.tasks || []
    worklogs.value = data.worklogs || []
    plansUrl.value = data.plans_url
    addUrl.value = data.new_entry_url
  } catch (e) {
    console.warn(e)
  }
})
</script>

<style scoped>
.heading { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin-bottom: 20px; }
h1 { margin: 0 auto 0 0; }
.heading a:not(.primary), button { font: inherit; font-weight: 600; color: #08695e; }
button { cursor: pointer; border: 1px solid #a6cfc9; border-radius: 8px; padding: 9px 12px; background: #eef9f7; }
button:hover { background: #daf5ef; }
p { color: #526576; font-size: 14px; }
</style>
