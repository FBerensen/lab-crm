<template>
  <div v-if="session?.authenticated" class="workspace">
    <aside class="sidebar">
      <div class="brand">
        <LabMark />
        LabCRM
        <span class="release" title="Предрелизная сборка 0.1.0-rc.1">RC 1</span>
        <button class="menu-button" :aria-expanded="menuOpen" aria-controls="sections"
                @click="menuOpen = !menuOpen">{{ menuOpen ? 'Закрыть' : 'Меню' }}<span v-if="unread && !menuOpen"> · {{ unread }}</span></button>
      </div>
      <div id="sections" class="sections" :class="{ open: menuOpen }">
        <div v-if="session.laboratory" class="lab-name">
          <span>Лаборатория</span>{{ session.laboratory }}
        </div>
        <a v-else-if="session.account_url" class="lab-name" :href="session.account_url">Назначить себе лабораторию ↗</a>
        <ReportInbox v-if="session.natcenter_supervisor" @unread="unread = $event" />
        <nav aria-label="Разделы лаборатории">
          <router-link v-for="item in visibleModules" :key="item.name" :to="item.path"
                       :class="{ 'router-link-active': item.name === 'microplants' && route.name === 'microplant' }"
                       @click="menuOpen = false"><UiIcon :name="item.name" />{{ item.meta.title }}</router-link>
        </nav>
        <div class="account">
          <a v-if="session.laboratories_url" class="manage-labs" :href="session.laboratories_url"><UiIcon name="people" />Лаборатории и заявки ↗</a>
          <a v-if="session.admin_url" :href="session.admin_url"><UiIcon name="settings" />Администрирование ↗</a>
          <form method="post" :action="session.logout_url">
            <input type="hidden" name="csrfmiddlewaretoken" :value="session.csrf_token" />
            <input type="hidden" name="next" value="/" />
            <span aria-hidden="true">{{ session.username.slice(0, 1).toUpperCase() }}</span>
            <strong>{{ session.username }}</strong>
            <button type="submit"><UiIcon name="logout" /> Выйти</button>
          </form>
        </div>
      </div>
    </aside>
    <main class="content">
      <div v-if="loadError" role="alert" class="card error">
        {{ loadError }} <button @click="reloadPage">Повторить</button>
      </div>
      <router-view v-else />
    </main>
  </div>
  <main v-else class="welcome">
    <section class="welcome-panel">
      <div class="brand"><LabMark /> LabCRM</div>
      <h1>Лабораторная CRM</h1>
      <template v-if="session">
        <p>Войдите под своей учётной записью. Доступные разделы зависят от вашей роли.</p>
        <a class="primary" :href="loginUrl">Войти в систему <span aria-hidden="true">→</span></a>
        <a class="register" :href="session.registration_url || '/api/register/'">Зарегистрироваться</a>
      </template>
      <template v-else-if="loadError">
        <p role="alert" class="error">{{ loadError }}</p>
        <button class="primary" @click="reloadPage">Повторить</button>
      </template>
      <p v-else role="status">Проверяем доступ…</p>
    </section>
  </main>
</template>

<script setup>
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import LabMark from './components/LabMark.vue'
import UiIcon from './components/UiIcon.vue'
import { modules } from './router'
import { loadError, session } from './services/api'

const ReportInbox = defineAsyncComponent(() => import('./modules/natcenter/ReportInbox.vue'))
const unread = ref(0)
const route = useRoute()
const menuOpen = ref(false)
const visibleModules = computed(() => session.value?.natcenter_only
  ? modules.filter(item => item.name === 'natcenter')
  : modules)
const loginUrl = computed(() => `${session.value.login_url}?next=${encodeURIComponent(route.fullPath)}`)
const reloadPage = () => window.location.reload()
watch(() => route.path, () => {
  menuOpen.value = false
  if (session.value) loadError.value = ''
})
</script>

<style src="./workspace.css"></style>
