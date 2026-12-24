<template>
  <div v-if="session?.authenticated" class="workspace">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-icon" aria-hidden="true">L</span>
        LabCRM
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
                       @click="menuOpen = false">{{ item.meta.title }}</router-link>
        </nav>
        <div class="account">
          <a v-if="session.laboratories_url" class="manage-labs" :href="session.laboratories_url">Лаборатории и заявки ↗</a>
          <a v-if="session.admin_url" :href="session.admin_url">Администрирование ↗</a>
          <form method="post" :action="session.logout_url">
            <input type="hidden" name="csrfmiddlewaretoken" :value="session.csrf_token" />
            <input type="hidden" name="next" value="/" />
            <strong>{{ session.username }}</strong>
            <button type="submit">Выйти</button>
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
      <div class="brand"><span class="brand-icon" aria-hidden="true">L</span> LabCRM</div>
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

<style>
.workspace { display: grid; grid-template-columns: 248px minmax(0, 1fr); min-height: 100vh; }
.sidebar { background: #102537; color: #fff; padding: 22px 16px; }
.brand { display: flex; align-items: center; gap: 10px; font-size: 22px; font-weight: 750; letter-spacing: -.5px; }
.brand-icon {
  display: grid; place-items: center; width: 34px; height: 34px; color: #0c3034;
  border-radius: 10px 10px 3px 10px; background: #68e0ca; font-weight: 850;
}
.sections { display: flex; flex-direction: column; min-height: calc(100vh - 100px); }
.lab-name { display: grid; gap: 4px; margin: 20px 10px 0; font-size: 14px; line-height: 1.45; overflow-wrap: anywhere; }
.lab-name span { color: #96f4d9; font-size: 12px; }
.sidebar .manage-labs { display: block; margin-bottom: 10px; }
.welcome .register { display: block; color: #08695e; font-size: 14px; font-weight: 600; margin-top: 20px; text-underline-offset: 3px; }
.sidebar nav { display: grid; gap: 3px; margin: 28px 0; }
.sidebar a, .sidebar button {
  color: #d3e2ed; font-size: 14px; font-weight: 500; text-decoration: none; line-height: 1.4;
}
.sidebar nav a { padding: 10px; border-radius: 7px; }
.sidebar nav a:hover { background: #213e50; }
.sidebar nav .router-link-active { background: #19444b; color: #96f4d9; box-shadow: inset 3px 0 #68e0ca; }
.sidebar button { cursor: pointer; border: 0; background: none; padding: 5px 0; text-decoration: underline; }
.menu-button { display: none; margin-left: auto; }
.account { margin-top: auto; border-top: 1px solid #335164; padding: 16px 8px 0; }
.account form { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 10px; }
.account strong { overflow-wrap: anywhere; font-size: 14px; }
.content { min-width: 0; padding: clamp(16px, 2vw, 32px); overflow-x: auto; }
.content h1 { font-size: clamp(22px, 2vw, 30px); margin: 0 0 24px; }
.welcome { display: grid; place-items: center; min-height: 100vh; background: #edf4f6; padding: 16px; box-sizing: border-box; }
.welcome-panel {
  background: #fff; max-width: 350px; padding: clamp(24px, 5vw, 42px); border-radius: 18px;
  box-shadow: 0 10px 32px #12334412; border: 1px solid #dce7eb;
}
.welcome h1 { margin: 36px 0 8px; font-size: 26px; letter-spacing: -.6px; }
.welcome p { margin: 0 0 24px; line-height: 1.55; color: #475569; }
.primary {
  display: inline-flex; gap: 16px; justify-content: center; border: none; align-items: center;
  background: #08695e; color: white; text-decoration: none; border-radius: 8px; padding: 12px 18px;
  font: inherit; font-weight: 600; cursor: pointer;
}
.primary:hover { background: #09574f; }
.primary:disabled { opacity: .6; cursor: default; }
.error, .welcome .error { color: #9f1239; }
.card { background: #fff; border: 1px solid #e1e9ee; border-radius: 12px; padding: 20px; margin-bottom: 20px; overflow-x: auto; }
.card h3 { margin-top: 0; font-size: 17px; }
table { width: 100%; border-collapse: collapse; background: #fff; }
th, td { padding: 10px 14px; border-bottom: 1px solid #e2e8f0; text-align: left; font-size: 14px; }
th { background: #f8fafc; color: #475569; font-weight: 600; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 99px; font-size: 12px; font-weight: 600; }
@media (max-width: 800px) {
  .workspace { display: block; }
  .sidebar { padding: 14px 18px; }
  .menu-button { display: inline-block; }
  .sections { display: none; min-height: auto; }
  .sections.open { display: flex; }
  .card { padding: 14px; }
}
@media print {
  .sidebar { display: none; }
  .workspace { display: block; }
  .content, .card { overflow: visible; padding: 0; }
}
</style>
