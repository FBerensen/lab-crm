import { format, parse, quantity } from '../worklog/consumables.js'

export const api = '/api/microplants/'
export const silent = { silent: true }
export const cardUrl = token => ({ name: 'microplant', params: { token } })
export const batchUrl = id => ({ name: 'microplants', query: { batch: String(id) } })
const rubles = new Intl.NumberFormat('ru-RU', { style: 'currency', currency: 'RUB' })
export const money = value => rubles.format(value || 0)
export const number = quantity

export function estimatedCost(count, price) {
  const units = parse(count, 4)
  const kopecks = parse(price, 2)
  if (units == null || units <= 0n || kopecks == null) return '—'
  // Округление до копеек соответствует ROUND_HALF_UP в журнале затрат.
  return money(format((units * kopecks + 5000n) / 10000n, 2))
}
