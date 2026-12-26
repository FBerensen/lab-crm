<template>
  <div>
    <h1>📦 Склад и хранение реактивов</h1>

    <div class="card">
      <h3>Партии на складе ({{ lots.length }})</h3>
      <table>
        <thead>
          <tr>
            <th>Код</th>
            <th>Наименование</th>
            <th>Категория</th>
            <th>Физический остаток</th>
            <th>Резерв</th>
            <th>Свободно</th>
            <th>Место хранения</th>
            <th>Годен до</th>
            <th>Допуск</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="lot in lots" :key="lot.id">
            <td><code>{{ lot.code }}</code></td>
            <td><strong>{{ lot.name }}</strong></td>
            <td>{{ lot.category }}</td>
            <td class="qty">{{ quantity(lot.quantity) }} {{ lot.unit }}</td>
            <td class="qty">{{ quantity(lot.reserved) }} {{ lot.unit }}</td>
            <td class="qty"><strong>{{ quantity(lot.free) }} {{ lot.unit }}</strong></td>
            <td>{{ lot.storage_place }}</td>
            <td>{{ lot.expiry }}</td>
            <td>{{ lot.released ? '✅ Допущен' : '⏳ На проверке' }}</td>
          </tr>
          <tr v-if="!lots.length">
            <td colspan="9" style="color: #64748b;">Партий на складе пока нет</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { fetchApi } from '../../services/api'
import { quantity } from '../worklog/consumables'

const lots = ref([])
onMounted(async () => {
  try {
    const data = await fetchApi('/api/warehouse/')
    lots.value = data.lots || []
  } catch (e) {
    console.warn(e)
  }
})
</script>

<style scoped>
.qty { white-space: nowrap; font-variant-numeric: tabular-nums; }
</style>
