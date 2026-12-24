<template>
  <fieldset :disabled="disabled">
    <legend>Исполнители · {{ count }}</legend>
    <div v-if="laboratory" class="lab">Лаборатория — {{ laboratory }}</div>
    <small v-if="!laboratory" class="empty">
      Лаборатория не назначена. Чтобы выбирать коллег, попросите администратора назначить вам лабораторию в админке.
    </small>
    <small v-else-if="!users.length" class="empty">В вашей лаборатории нет других доступных сотрудников.</small>
    <label v-if="expandable && (users.length || active)" class="person">
      <input v-model="active" type="checkbox" name="group" /> Указать коллег
    </label>
    <template v-if="active">
      <label class="person">
        <input v-model="own" name="actor_participated" type="checkbox" />
        Я участвую в работе ({{ session.username }})
      </label>
      <small>Снимите отметку, если только заполняете журнал.</small>
      <template v-if="users.length">
        <input v-model="search" type="search" aria-label="Поиск коллег"
               placeholder="Имя или логин коллеги" @keydown.enter.prevent />
        <div class="people">
          <label v-for="user in matches" :key="user.id" class="person">
            <input v-model="ids" type="checkbox" name="teammates" :value="user.id" />
            <span>{{ user.name || user.username }} <small v-if="user.name">· {{ user.username }}</small></span>
          </label>
          <p v-if="!matches.length" role="status">Коллеги не найдены.</p>
        </div>
        <small v-if="hidden.length">Также выбраны — {{ hidden.join(', ') }}</small>
      </template>
      <p v-if="!count" role="status" class="error">Укажите хотя бы одного исполнителя.</p>
    </template>
  </fieldset>
</template>

<script setup>
import { computed, ref } from 'vue'
import { session } from '../../services/api'

const props = defineProps({ users: Array, laboratory: String, disabled: Boolean, expandable: Boolean })
const active = defineModel('active', { type: Boolean, default: true })
const own = defineModel('own', { type: Boolean, required: true })
const ids = defineModel('ids', { type: Array, required: true })
const search = ref('')
const count = computed(() => active.value ? ids.value.length + Number(own.value) : 1)
const matches = computed(() => {
  const query = search.value.trim().toLowerCase()
  return props.users.filter(user => [user.username, user.name].some(value => value?.toLowerCase().includes(query)))
})
const hidden = computed(() => props.users
  .filter(user => ids.value.includes(user.id) && !matches.value.includes(user))
  .map(user => user.username))
</script>

<style scoped>
fieldset { margin: 18px 0; padding: 0; border: 0; min-width: 0; font-size: 14px; }
legend { padding: 0; font-weight: 600; }
.lab { margin-top: 6px; color: #08695e; }
small { font-size: 13px; color: #526576; }
.empty { display: block; margin-top: 6px; line-height: 1.5; }
.person { display: flex; gap: 9px; align-items: center; padding: 8px 0; cursor: pointer; }
input[type=checkbox] { width: 17px; height: 17px; flex-shrink: 0; margin: 0; accent-color: #08695e; }
input[type=search] {
  margin: 10px 0 4px; width: 100%; box-sizing: border-box; padding: 9px 10px;
  border: 1px solid #bacbd4; border-radius: 8px; color: inherit; font: inherit; font-size: 16px;
}
.people { max-height: 140px; overflow-y: auto; }
.people .person + .person { border-top: 1px solid #edf2f5; }
</style>
