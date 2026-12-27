<template>
  <article>
    <header class="mp-row mp-heading">
      <div class="mp-identity">
        <UiIcon :name="data.token ? 'microplants' : 'solutions'" />
        <div class="mp-kicker">{{ data.token ? 'Паспорт образца' : 'Партия среды' }}</div>
        <h1>{{ data.code }}</h1>
      </div>
      <div class="mp-row">
        <button v-if="data.can_edit" type="button" class="mp-btn" @click="$emit('dialog', 'edit')">Изменить карточку</button>
        <button v-if="data.token" type="button" class="mp-btn" @click="$emit('dialog', 'child')">+ Дочерний образец</button>
      </div>
    </header>
    <div :class="{ 'mp-overview': data.token }">
      <section class="card mp-record">
        <div class="mp-row">
          <h2>{{ data.token ? [data.crop, data.variety].filter(Boolean).join(' · ') : data.title }}</h2>
          <span v-if="data.token" class="mp-state" :class="data.status">{{ data.status_name }}</span>
        </div>
        <div v-if="data.batch" class="mp-medium">
          <UiIcon name="solutions" />
          <span class="mp-kicker">Партия среды</span>
          <router-link :to="batchUrl(data.batch.id)" class="mp-link">{{ data.batch.code }} · {{ data.batch.title }} ↗</router-link>
          <span>Кто приготовил · <b>{{ data.batch.prepared_by.name }}</b> · {{ formatTime(data.batch.date) }}</span>
        </div>
        <dl class="mp-facts">
          <template v-if="data.token">
            <div><dt>Ответственный</dt><dd>{{ data.owner.name }}</dd></div>
            <div><dt>Количество</dt><dd>{{ data.quantity }} шт.</dd></div>
            <div><dt>Место хранения</dt><dd>{{ data.location || '—' }}</dd></div>
            <div><dt>Дата регистрации</dt><dd>{{ formatTime(data.date) }}</dd></div>
            <div><dt>Каталожный номер</dt><dd>{{ data.catalogue || '—' }}</dd></div>
            <div><dt>Происхождение</dt><dd>{{ data.origin || '—' }}</dd></div>
            <div v-if="!data.batch"><dt>Партия среды</dt><dd>Не указана</dd></div>
            <div v-if="data.parent"><dt>Исходный образец</dt>
              <dd><router-link class="mp-link" :to="cardUrl(data.parent.token)">{{ data.parent.code }} ↗</router-link></dd>
            </div>
          </template>
          <template v-else>
            <div><dt>Кто приготовил</dt><dd>{{ data.prepared_by.name }}</dd></div>
            <div><dt>Дата приготовления</dt><dd>{{ formatTime(data.date) }}</dd></div>
          </template>
          <div class="mp-wide"><dt>{{ data.token ? 'Дочерние образцы' : 'Образцы с этой партией' }} · {{ data.card_count }}</dt>
            <dd v-if="rows.related.length" class="mp-related">
              <router-link v-for="row in rows.related" :key="row.token" class="mp-link" :to="cardUrl(row.token)">{{ row.code }} ↗</router-link>
              <button v-if="next.related" type="button" class="mp-link" :disabled="loading.related" @click="more('related')">Ещё образцы</button>
              <span v-if="errors.related" role="alert">{{ errors.related }}</span>
            </dd>
          </div>
          <div v-if="data.note" class="mp-wide"><dt>Примечание</dt><dd class="mp-note">{{ data.note }}</dd></div>
        </dl>
        <small>Автор записи · {{ data.created_by.name }} · {{ formatTime(data.created_at) }}</small>
      </section>
      <PlantLabel v-if="data.token" :card="data" />
    </div>

    <section class="card mp-charges">
      <div class="mp-row">
        <h2><UiIcon name="costs" /> {{ data.token ? 'Расходы на образец' : 'Расходы на партию' }} · {{ money(data.cost_total) }}</h2>
        <button class="primary" type="button" @click="$emit('dialog', 'cost')">+ Добавить расход</button>
      </div>
      <p v-if="data.batch" class="mp-quiet">Расходы на всю партию
        <router-link class="mp-link" :to="batchUrl(data.batch.id)">{{ data.batch.code }}</router-link>
        учтены отдельно и составляют {{ money(data.batch_cost_total) }}.
      </p>
      <p v-if="!data.costs.length" class="mp-quiet">Расходов пока нет.</p>
      <div v-for="item in rows.costs" :key="item.id" class="mp-entry">
        <div class="mp-row"><strong>{{ item.title }}</strong><b>{{ money(item.total) }}</b></div>
        <div class="mp-row">
          <span>{{ item.kind_name }}<template v-if="item.movement"> · Списание № {{ item.movement }}</template></span>
          <span>{{ number(item.quantity) }} {{ item.unit }} × {{ money(item.price) }}</span>
        </div>
        <small>{{ formatTime(item.date) }} · {{ item.actor.name }}</small>
        <span v-if="item.note" class="mp-note">{{ item.note }}</span>
      </div>
      <button v-if="next.costs" type="button" class="mp-link" :disabled="loading.costs" @click="more('costs')">Ещё расходы</button>
      <p v-if="errors.costs" role="alert">{{ errors.costs }}</p>
    </section>
    <section class="card mp-history">
      <h2><UiIcon name="timeline" /> История</h2>
      <div v-for="event in rows.events" :key="event.id" class="mp-entry">
        <div class="mp-row"><strong>{{ event.title }}</strong><small>{{ formatTime(event.at) }} · {{ event.actor.name }}</small></div>
        <div v-for="change in event.changes" :key="change.name" class="mp-changes">
          <span>{{ change.name }}</span><span>{{ change.before || change.before === 0 ? change.before : '—' }} → {{ change.after || change.after === 0 ? change.after : '—' }}</span>
        </div>
        <span v-if="event.comment" class="mp-note">{{ event.comment }}</span>
      </div>
      <button v-if="next.events" type="button" class="mp-link" :disabled="loading.events" @click="more('events')">Ранее в истории</button>
      <p v-if="errors.events" role="alert">{{ errors.events }}</p>
    </section>
  </article>
</template>

<script setup>
import { reactive, shallowReactive } from 'vue'
import { fetchApi } from '../../services/api'
import UiIcon from '../../components/UiIcon.vue'
import { formatTime } from '../natcenter/stages'
import PlantLabel from './PlantLabel.vue'
import { api, batchUrl, cardUrl, money, number, silent } from './plants'

const props = defineProps({ data: { type: Object, required: true } })
defineEmits(['dialog'])
const initial = props.data
const rows = shallowReactive({ costs: initial.costs, events: initial.events, related: initial.children || initial.cards })
const next = reactive({ ...initial.next })
const errors = reactive({})
const loading = reactive({})
async function more(section) {
  if (loading[section] || !next[section]) return
  const resource = initial.token || 'batches/' + initial.id
  const query = new URLSearchParams({ section, before: next[section] })
  loading[section] = true
  errors[section] = ''
  try {
    const result = await fetchApi(api + resource + '/?' + query, silent)
    rows[section] = rows[section].concat(result.rows)
    next[section] = result.next
  } catch (e) {
    errors[section] = e.message
  } finally { loading[section] = false }
}
</script>

<style scoped>
.mp-identity { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; column-gap: 14px; }
.mp-identity .ui-icon { grid-row: span 2; background: #d3efe8; color: #067464; width: 26px; height: 26px; padding: 13px; border-radius: 15px; }
.mp-heading .mp-btn:last-child { background: #e2f4ef; border-color: #b6ded5; color: #086459; }
.mp-heading .mp-btn:last-child:hover { background: #d0eee6; }
.mp-overview { display: grid; grid-template-columns: minmax(0, 1.65fr) minmax(320px, 1fr); align-items: start; column-gap: 18px; }
.mp-medium {
  display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; column-gap: 14px; row-gap: 4px;
  background: linear-gradient(110deg, #e1f4ef, #f1f8f6); padding: 14px; border-radius: 12px; margin-top: 16px;
}
.mp-medium .ui-icon { grid-row: span 3; color: #067464; width: 22px; height: 22px; padding: 10px; background: #fff; border-radius: 12px; }
.mp-medium span:last-child { font-size: 13px; color: #345562; }
.mp-facts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin: 20px 0; }
.mp-wide { grid-column: 1 / -1; }
.mp-facts dt, .mp-changes span:first-child { font-size: 13px; color: #53647b; }
.mp-facts dd { margin: 4px 0 0; font-weight: 600; }
.mp-related { display: flex; flex-wrap: wrap; gap: 8px; }
.mp-related a { padding: 5px 9px; border: 1px solid #cce2e2; border-radius: 7px; color: #12645c; font-size: 14px; }
.mp-record > small { display: block; border-top: 1px solid #e1e9ee; padding-top: 12px; }
.mp-charges h2 .ui-icon, .mp-history h2 .ui-icon { color: #087166; margin-right: 4px; width: 21px; height: 21px; vertical-align: text-bottom; }
.mp-entry { display: grid; gap: 6px; border-top: 1px solid #e1e9ee; padding-top: 14px; margin-top: 14px; }
.mp-history .mp-entry { margin: 0 0 0 9px; padding: 18px 0 4px 20px; position: relative; border: none; }
.mp-history .mp-entry::before {
  content: ''; position: absolute; z-index: 1; background: #148774; width: 9px; height: 9px;
  top: 24px; left: -4px; border-radius: 50%; box-shadow: 0 0 0 4px #dff3ec;
}
.mp-history .mp-entry:has(+ .mp-entry)::after { content: ''; position: absolute; inset: 25px auto -25px 0; width: 1px; background: #c1e3d9; }
.mp-note { white-space: pre-line; font-weight: 400; }
.mp-changes { display: grid; grid-template-columns: minmax(100px, 20%) 1fr; gap: 6px; }
@media (max-width: 995px) { .mp-overview { display: block; } }
@media (max-width: 600px) {
  .mp-medium { grid-template-columns: minmax(0, 1fr); }
  .mp-medium .ui-icon { display: none; }
  .mp-charges .primary { width: 100%; }
  .mp-entry .mp-row { gap: 4px 10px; }
  .mp-heading { gap: 14px; }
}
@media (max-width: 440px) {
  .mp-facts { gap: 12px; font-size: 14px; }
  .mp-changes { grid-template-columns: minmax(0, 1fr); gap: 2px; }
  .mp-entry { font-size: 14px; }
}
</style>
