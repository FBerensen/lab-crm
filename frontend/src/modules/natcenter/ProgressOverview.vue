<template>
  <div class="overview">
    <section class="card">
      <h3><UiIcon name="pie" />Состояние образцов</h3>
      <p>Весь журнал на сегодня</p>
      <div v-if="counts.all" class="summary">
        <button class="ring" :style="{ background: gradient }" :aria-label="'Все образцы · ' + counts.all"
                @click="show('all', 'Все образцы')">
          <span><strong>{{ number(counts.all) }}</strong>всего</span>
        </button>
        <div class="legend">
          <button v-for="[key, label] in groups" :key="key" :disabled="!counts[key]" @click="show(key, label)">
            <i :class="key"></i>{{ label }}<b>{{ number(counts[key]) }}</b>
          </button>
        </div>
      </div>
      <p v-else>В журнале пока нет образцов.</p>
    </section>
    <section class="card">
      <h3><UiIcon name="chart" />Этапы по образцам</h3>
      <p>Нажмите на число, чтобы увидеть образцы и исполнителей.</p>
      <div class="matrix">
        <span></span>
        <span v-for="status in statuses" :key="status"><i :class="status"></i>{{ statusLabels[status] }}</span>
        <template v-for="s in stages" :key="s.id">
          <div class="stage">
            {{ s.title }}
            <div class="track" aria-hidden="true">
              <i v-for="status in statuses" :key="status" :class="status"
                 :style="{width: share(progress.stages[s.id][status], counts.all) + '%'}"></i>
            </div>
          </div>
          <button v-for="status in statuses" :key="status" :data-status="status" :disabled="!progress.stages[s.id][status]"
                  :aria-label="[s.title, statusLabels[status], progress.stages[s.id][status]].join(' · ')"
                  @click="show(s.id + ':' + status, s.title + ' · ' + statusLabels[status])">
            {{ number(progress.stages[s.id][status]) }}
          </button>
        </template>
      </div>
    </section>
  </div>
</template>
<script setup>
import { computed } from 'vue'
import UiIcon from '../../components/UiIcon.vue'
import { number, share } from './insights'
import { stages, statusLabels } from './stages'
const props = defineProps({ progress: Object })
const emit = defineEmits(['select'])
function show(filter, title) {
  emit('select', { filter, title })
}
const counts = computed(() => props.progress.counts)
const groups = [['complete', 'Завершены'], ['started', 'В работе'], ['untouched', 'Не начаты'], ['failed', 'Есть неудачи']]
const statuses = ['done', 'pending', 'failed']
const gradient = computed(() => {
  let n = 0
  const stops = groups.map(([key]) => {
    const start = share(n, counts.value.all)
    n += counts.value[key]
    return 'var(--' + key + ') ' + start + '% ' + share(n, counts.value.all) + '%'
  })
  return 'conic-gradient(' + stops.join(', ') + ')'
})
</script>
<style scoped>
.overview {
  --complete: #089786; --started: #4676dc; --untouched: #d6e0e9; --failed: #ea8944;
  display: grid; grid-template-columns: minmax(0, 4fr) minmax(0, 6fr); gap: 16px;
  font-variant-numeric: tabular-nums;
}
.card { margin-bottom: 0; container-type: inline-size; }
h3 { margin-bottom: 6px; display: flex; align-items: center; gap: 8px; }
h3 .ui-icon { color: #087c71; width: 20px; height: 20px; }
p, .matrix span { color: #526576; font-size: 13px; margin: 0 0 14px; line-height: 1.4; }
button {
  background: none; padding: 6px; border: 0; cursor: pointer; border-radius: 6px; color: inherit; font: inherit;
  font-size: 14px; min-width: 0; font-variant-numeric: tabular-nums;
}
button:enabled:hover { background-color: #e8f6f3; color: #065e55; }
button:disabled { color: #64748b; cursor: default; }
.summary { display: flex; align-items: center; gap: clamp(12px, 7cqw, 32px); margin-top: 20px; }
.ring { width: min(42%, 162px); aspect-ratio: 1; padding: 5%; border-radius: 50%; }
.ring:hover { outline: 3px solid #d5efea; }
.ring span {
  display: flex; border-radius: inherit; background: white; height: 100%; color: #526576; font-size: 13px;
  flex-direction: column; align-items: center; justify-content: center;
}
.ring strong { font-size: clamp(16px, 6.7cqw, 30px); color: #102537; letter-spacing: -.5px; }
.legend { flex: 1; }
.legend button { display: flex; width: 100%; align-items: center; gap: 8px; padding: 10px 4px; text-align: left; }
.legend b { margin-left: auto; }
i { display: inline-block; flex-shrink: 0; width: 9px; height: 9px; border-radius: 50%; }
.complete, .done { background: var(--complete); }
.started { background: var(--started); }
.untouched, .pending { background: var(--untouched); }
.failed { background: var(--failed); }
.matrix { display: grid; grid-template-columns: minmax(120px, 1fr) repeat(3, minmax(0, 24%)); align-items: center; row-gap: 9px; }
.matrix span { margin: 0; line-height: 1.2; text-align: center; font-size: 12px; }
.matrix span i { margin-right: 5px; }
.matrix button { font-weight: 650; color: #08695e; }
.matrix button:enabled { background: #ebf8f6; margin: 0 10%; }
.matrix button:enabled[data-status=pending] { color: #374e6a; background: #f0f4f9; }
.matrix button:enabled[data-status=failed] { color: #984504; background: #fff3e4; }
.matrix button:enabled:hover { box-shadow: inset 0 0 0 1px currentColor; }
@media screen and (prefers-reduced-motion: no-preference) {
  .track { transform-origin: left; animation: expand-track .4s ease-out; }
  .ring { animation: appear .34s ease-out; }
  .legend button:enabled:hover { transform: translateX(2px); }
}
.matrix button:disabled { font-weight: 400; color: #64748b; }
.stage { font-size: 13px; font-weight: 550; }
.track { background: #e6ecf1; display: flex; height: 6px; margin: 6px 6px 0 0; border-radius: 4px; overflow: hidden; }
.track i { border-radius: 0; }
@container (max-width: 355px) {
  .matrix { grid-template-columns: minmax(0, 1fr) repeat(3, 21%); }
  .matrix button:enabled { margin: 0 2px; padding-inline: 1px; }
  .matrix span { font-size: 11px; overflow-wrap: anywhere; hyphens: auto; }
  .matrix span i { display: block; margin: 0 auto 4px; }
  .stage, .legend button { font-size: 12px; }
  .legend button { gap: 5px; }
  .summary { gap: 10px; }
}
@media (max-width: 1180px) and (min-width: 801px), (max-width: 795px) {
  .overview { grid-template-columns: 1fr; }
  .summary { justify-content: center; margin-top: 12px; }
  .legend { max-width: 290px; }
}
</style>
