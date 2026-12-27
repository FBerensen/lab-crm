export function quantity(value) {
  return String(value).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '').replace('.', ',')
}

// Единица расчёта — 0,0001 от единицы склада. На сервер всегда уходит точная
// десятичная строка в единице карточки, независимо от выбора в поле «Факт».
const volume = { л: 6, мл: 3, мкл: 0 }
const mass = { кг: 9, г: 6, мкг: 0 }
const scale = 10000n
const limit = 9999999999999999n

function unitsFor(unit) {
  return Object.hasOwn(volume, unit) ? volume : Object.hasOwn(mass, unit) ? mass : {}
}

function places(row) {
  const units = unitsFor(row.unit)
  return row.inputUnit === row.unit ? 4 : 4 + units[row.inputUnit] - units[row.unit]
}

export function parse(value, digits = 4) {
  const match = /^([0-9]{1,21})(?:[.,]([0-9]{1,13}))?$/.exec(value)
  if (!match) return null
  const [, whole, fraction = ''] = match
  if (digits >= 0) {
    if (fraction.length > digits) return null
    return BigInt(whole + fraction.padEnd(digits, '0'))
  }
  // Например, для склада в литрах минимальный шаг в мкл равен 100.
  const multiple = 10n ** BigInt(-digits)
  return !fraction && BigInt(whole) % multiple === 0n ? BigInt(whole) / multiple : null
}

export function format(amount, digits = 4) {
  if (amount === 0n) return '0'
  if (amount < 0n) return '-' + format(-amount, digits)
  if (digits <= 0) return String(amount) + '0'.repeat(-digits)
  const text = String(amount).padStart(digits + 1, '0')
  return (text.slice(0, -digits) + '.' + text.slice(-digits)).replace(/\.?0+$/, '')
}

export function asCount(value) {
  return /^[0-9]{1,12}$/.test(value) ? Number(value) : null
}

function read(row, value) {
  if (row.counted && asCount(value) == null) return null
  const amount = parse(value, places(row))
  return amount != null && amount <= limit ? amount : null
}

export function stockValue(row) {
  const amount = read(row, row.total)
  return amount == null ? null : format(amount)
}

export function setTotal(row, value) {
  row.total = value
  const total = read(row, value) ?? 0n
  let reserved = parse(row.reserved_first)
  if (row.counted) reserved -= reserved % scale
  row.fromReserve = quantity(format(total < reserved ? total : reserved, places(row)))
}

export function resetTotal(row) {
  setTotal(row, quantity(format(parse(row.suggested), places(row))))
}

export function prepareRow(row, fromSaved) {
  const item = { ...row, total: '', fromReserve: '0', inputUnit: row.unit, units: Object.keys(unitsFor(row.unit)) }
  if (fromSaved) {
    item.total = quantity(format(parse(row.free) + parse(row.reserved)))
    item.fromReserve = quantity(format(parse(row.reserved)))
  } else if (row.suggested != null) {
    resetTotal(item)
  }
  return item
}

export function changeUnit(row, unit) {
  if (!row.units.includes(unit)) return
  const total = read(row, row.total)
  const reserved = read(row, row.fromReserve)
  if ((row.total !== '' && total == null) || reserved == null) return
  row.inputUnit = unit
  row.total = total == null ? '' : quantity(format(total, places(row)))
  row.fromReserve = quantity(format(reserved, places(row)))
}

export function split(row) {
  const total = read(row, row.total)
  const reserved = read(row, row.fromReserve)
  if (total == null || reserved == null || reserved > total || reserved > parse(row.reserve)) return null
  return { id: row.id, free: format(total - reserved), reserved: format(reserved) }
}

export function difference(row, reference) {
  const total = read(row, row.total)
  if (reference == null || total == null) return ''
  const baseline = parse(reference)
  if (baseline == null) return ''
  const delta = total - baseline
  return delta === 0n ? '' : (delta > 0n ? '+' : '') + quantity(format(delta))
}

export function warning(row) {
  const total = read(row, row.total)
  if (total == null) {
    if (row.counted) return 'Укажите целое количество от 0.'
    return 'Укажите число от 0 с шагом ' + quantity(format(1n, places(row))) + ' ' + row.inputUnit + '.'
  }
  const reserved = read(row, row.fromReserve)
  if (reserved == null || reserved > total || reserved > parse(row.reserve)) return 'Проверьте количество из резерва задачи.'
  if (total === 0n) return ''
  if (!row.usable) return 'Позиция не допущена к списанию или истёк срок годности.'
  const missing = total - reserved - parse(row.available)
  if (missing > 0n) return 'Не хватает ' + quantity(format(missing)) + ' ' + row.unit + ' на складе. Для списания пополните остаток или проверьте факт.'
  return row.remaining != null && total > parse(row.remaining) ? 'Факт превышает остаток плана задачи.' : ''
}
