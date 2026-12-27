import test from 'node:test'
import assert from 'node:assert/strict'
import { project } from '../src/modules/assays/stockLedger.js'
import { estimatedCost } from '../src/modules/microplants/plants.js'

const lot = { id: 1, code: 'INK', unit: 'мл', free: '1.0000', usable: true }
const line = (label, actual = '500', total = '500') => ({ label, actual, total, lot })

test('Строки одной партии суммируются до перевода в единицу склада', () => {
  const result = project([line('А', '499,95'), line('Б', '500.05')])
  assert.ok(result.valid)
  assert.deepEqual(result.changes, { А: '499.95', Б: '500.05' })
  assert.deepEqual(result.debits, ['INK · 1 мл'])
  assert.equal(project([line('А', '499.95')]).valid, false)
  assert.equal(project([line('А'), line('Б', '500,1')]).warnings.size, 2)
})

test('Нет округления, отрицательных, недоступных или пустых проводок', () => {
  for (const value of ['0', '5,00001', '-10', '', '0,01', '1e2', '1001']) {
    assert.equal(project([line('А', value)]).valid, false, value)
  }
  for (const disabled of [null, { ...lot, usable: false }, { ...lot, unit: 'г' }]) {
    assert.ok(!project([{ ...line('А'), lot: disabled }]).valid)
  }
})

test('Ноль явно исключает строку без привязки и не меняет остальной расход', () => {
  const result = project([line('А'), { ...line('__proto__', '0'), lot: null }])
  assert.ok(result.valid)
  assert.deepEqual(Object.keys(result.changes), ['__proto__'])
  assert.equal(result.changes.__proto__, '0')
  assert.deepEqual(result.debits, ['INK · 0,5 мл'])
})

test('Учитывается точность остатков в литрах и микролитрах', () => {
  for (const [unit, amount, balance] of [['л', '100', '0,0001'], ['мкл', '0,0001', '0.0001']]) {
    const result = project([{ ...line('А', amount), lot: { ...lot, unit, free: balance } }])
    assert.ok(result.valid)
    assert.equal(result.debits[0], 'INK · 0,0001 ' + unit)
  }
})

test('Сумма затрат в паспорте округляется до копеек', () => {
  assert.ok(estimatedCost('2,5', '5,29').includes('13,23'))
  assert.ok(estimatedCost('0,5', '0,01').includes('0,01'))
  assert.equal(estimatedCost('', '3'), '—')
})
