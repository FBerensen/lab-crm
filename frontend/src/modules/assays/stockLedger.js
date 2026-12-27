import { parse, format, quantity } from '../worklog/consumables.js'

const ratios = new Map([['мкл', 1n], ['мл', 1000n], ['л', 1000000n]])

// Проверяем готовый складской документ. Сначала объединяем строки одной партии,
// затем переводим сумму в единицу склада без округления или потери остатка.
export function project(rows) {
  const groups = new Map()
  const changes = []
  const warnings = new Map()
  for (const { label, total, actual, lot, ambiguous } of rows) {
    const amount = /^\d{1,12}([,.]\d{1,4})?$/.test(actual) ? parse(actual) : null
    if (amount === null) {
      warnings.set(label, 'Укажите факт с точностью до 4 знаков после запятой')
      continue
    }
    if (parse(total) !== amount) changes.push([label, format(amount)])
    if (amount === 0n) continue
    if (!lot || !ratios.has(lot.unit)) {
      warnings.set(label, ambiguous ? 'Найдено несколько партий' : 'Выберите партию')
      continue
    }
    if (!groups.has(lot.id)) groups.set(lot.id, { lot, amount: 0n, labels: [] })
    const group = groups.get(lot.id)
    group.amount += amount
    group.labels.push(label)
  }

  const debits = []
  for (const { lot, amount, labels } of groups.values()) {
    const ratio = ratios.get(lot.unit)
    const free = parse(lot.free)
    let message = ''
    if (!lot.usable) message = 'Партия недоступна'
    else if (amount % ratio) message = 'Шаг складского учёта ' + quantity(format(ratio)) + ' мкл'
    else if (free === null || amount / ratio > free) message = 'Не хватает остатка по всем строкам партии'
    if (message) labels.forEach(label => warnings.set(label, message))
    else debits.push(lot.code + ' · ' + quantity(format(amount / ratio)) + ' ' + lot.unit)
  }
  return { changes: Object.fromEntries(changes), warnings, debits, valid: !warnings.size && debits.length > 0 }
}
