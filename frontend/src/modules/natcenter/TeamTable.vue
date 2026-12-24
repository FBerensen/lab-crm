<template>
  <table v-if="teams.length" :aria-label="label">
    <thead>
      <tr>
        <th>Исполнители</th>
        <th v-for="stage in stages" :key="stage.id">{{ stage.title }}</th>
        <th>Всего этапов</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="group in teams" :key="JSON.stringify(group.members)">
        <td><strong>{{ group.members.join(', ') }}</strong></td>
        <td v-for="stage in stages" :key="stage.id">{{ group[stage.id] }}</td>
        <td><strong>{{ group.done }}</strong></td>
      </tr>
    </tbody>
  </table>
  <p v-else>За выбранный период записей нет.</p>
</template>
<script setup>
import { stages } from './stages'
defineProps({ teams: Array, label: String })
</script>
<style scoped>
@import './reports.css';
table { min-width: 630px; }
</style>
