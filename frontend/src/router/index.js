import { createRouter, createWebHistory } from 'vue-router'
import { loadSession, session } from '../services/api'

export const modules = [
  { path: '/documents', name: 'documents', component: () => import('../modules/registry/DocumentsView.vue'), meta: { title: 'Протоколы по маркерам' } },
  { path: '/assays', name: 'assays', component: () => import('../modules/assays/AssaysView.vue'), meta: { title: 'ПЦР и рестрикция' } },
  { path: '/equipment', name: 'equipment', component: () => import('../modules/equipment/EquipmentView.vue'), meta: { title: 'Запись на приборы' } },
  { path: '/natcenter', name: 'natcenter', component: () => import('../modules/natcenter/NatCenterView.vue'), meta: { title: 'Наццентр' } },
  { path: '/electrophoresis', name: 'electrophoresis', component: () => import('../modules/electrophoresis/ElectrophoresisView.vue'), meta: { title: 'Гель-электрофорез' } },
  { path: '/dna-extraction', name: 'dna_extraction', component: () => import('../modules/dna_extraction/DnaExtractionView.vue'), meta: { title: 'Выделение ДНК' } },
  { path: '/samples', name: 'samples', component: () => import('../modules/samples/SamplesView.vue'), meta: { title: 'Каталог образцов' } },
  { path: '/microplants', name: 'microplants', component: () => import('../modules/microplants/MicroplantsView.vue'), meta: { title: 'Микроклональное размножение' } },
  { path: '/warehouse', name: 'warehouse', component: () => import('../modules/warehouse/WarehouseView.vue'), meta: { title: 'Склад и хранение' } },
  { path: '/solutions', name: 'solutions', component: () => import('../modules/solutions/SolutionsView.vue'), meta: { title: 'Приготовление растворов' } },
  { path: '/worklog', name: 'worklog', component: () => import('../modules/worklog/WorklogView.vue'), meta: { title: 'Задачи и журнал работ' } },
  { path: '/knowledge', name: 'knowledge', component: () => import('../modules/knowledge/KnowledgeView.vue'), meta: { title: 'База знаний' } }
]

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/assays' },
    ...modules,
    { path: '/labels/:labelId', name: 'plantlabel', component: () => import('../modules/microplants/ScanLabel.vue'), meta: { title: 'Этикетка МКР' } },
    { path: '/microplants/:token', name: 'microplant', component: () => import('../modules/microplants/MicroplantsView.vue'), meta: { title: 'Паспорт МКР' } },
    { path: '/:pathMatch(.*)*', redirect: '/' }
  ],
  scrollBehavior: () => ({ top: 0 })
})
router.beforeEach(async to => {
  if (!session.value) await loadSession()
  if (session.value?.natcenter_only && to.name !== 'natcenter') {
    return { name: 'natcenter', replace: true }
  }
})
router.afterEach(to => { document.title = `${to.meta.title} · LabCRM` })
export default router
