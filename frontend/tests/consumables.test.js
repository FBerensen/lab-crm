import { test } from 'node:test'
import assert from 'node:assert/strict'
import { asCount, changeUnit, difference, prepareRow, quantity, resetTotal, setTotal, split, stockValue, warning } from '../src/modules/worklog/consumables.js'

const labels = {
  id: 3, counted: true, suggested: '4', reserve: '3.0000', reserved_first: '2.0000',
  free: '3.0000', reserved: '3.0000'
}

test('Черновик предлагает доступный резерв задачи и остаток из свободного запаса', () => {
  const row = prepareRow(labels, false)
  assert.deepEqual(split(row), { id: 3, free: '2', reserved: '2' })
  setTotal(row, '1')
  assert.deepEqual(split(row), { id: 3, free: '0', reserved: '1' })
  setTotal(row, '0')
  assert.deepEqual(split(row), { id: 3, free: '0', reserved: '0' })
})

test('Открытие сохранённой заявки оставляет введённый факт и источник без изменений', () => {
  const row = prepareRow(labels, true)
  assert.equal(row.total, '6')
  assert.deepEqual(split(row), { id: 3, free: '3', reserved: '3' })
  setTotal(row, row.suggested)
  assert.equal(row.total, '4')
  assert.equal(quantity('100.0000'), '100')
  assert.equal(quantity('0.1250'), '0,125')
})

test('Нет предложения без состава группы, заполнить факт нужно вручную', () => {
  const empty = prepareRow({ ...labels, suggested: null }, false)
  assert.equal(empty.total, '')
  assert.equal(split(empty), null)
  for (const value of ['1.2', '-1', '1e10', ' ', '1234567890123']) assert.equal(asCount(value), null)
  assert.equal(split({ ...empty, total: '6', fromReserve: '4' }), null)
  assert.equal(split({ ...empty, total: '1', fromReserve: '2' }), null)
})

const ink = {
  id: 5, counted: false, unit: 'мл', suggested: '1.2500', available: '10.0000', usable: true,
  reserve: '0.2000', reserved_first: '0.2000', free: '0.1000', reserved: '0.2000'
}

test('Дробный расход, разница и резерв не теряют точность при смене единицы', () => {
  const row = prepareRow(ink, false)
  assert.equal(row.total, '1,25')
  changeUnit(row, 'мкл')
  assert.equal(row.total, '1250')
  assert.equal(row.fromReserve, '200')
  setTotal(row, '1275,1')
  assert.equal(difference(row, row.suggested), '+0,0251')
  assert.deepEqual(split(row), { id: 5, free: '1.0751', reserved: '0.2' })
  changeUnit(row, 'г')
  assert.equal(row.inputUnit, 'мкл')
  resetTotal(row)
  assert.equal(row.total, '1250')
  changeUnit(row, 'мл')
  assert.equal(row.total, '1,25')
  assert.equal(warning(row), '')
})

test('Избыточную точность нельзя сохранить или незаметно округлить', () => {
  const row = prepareRow(ink, true)
  assert.equal(row.total, '0,3')
  assert.equal(stockValue(row), '0.3')
  for (const value of ['0.00001', '-0.1', '0,2.1', '1e3', '1000000000000', 'NaN']) {
    setTotal(row, value)
    assert.equal(split(row), null)
  }
  setTotal(row, '0.3')
  assert.deepEqual(split(row), { id: 5, free: '0.1', reserved: '0.2' })
  changeUnit(row, 'мкл')
  setTotal(row, '0,01')
  assert.equal(split(row), null)
  assert.match(warning(row), /0,1 мкл/)
  setTotal(row, '0,1')
  assert.deepEqual(split(row), { id: 5, free: '0', reserved: '0.0001' })
})

test('Ввод в граммах для склада в килограммах и точная проверка нехватки', () => {
  const row = prepareRow({ ...ink, unit: 'кг', available: '0.1000' }, false)
  changeUnit(row, 'г')
  setTotal(row, '300.1')
  assert.equal(stockValue(row), '0.3001')
  assert.match(warning(row), /0,0001 кг/)
  changeUnit(row, 'мкг')
  assert.equal(row.total, '300100000')
  assert.equal(split(row).free, '0.1001')
  setTotal(row, '1')
  assert.equal(split(row), null)
  assert.match(warning(row), /100000 мкг/)
})

test('Сохраняется каждый разряд складского значения на границах диапазона', () => {
  const row = prepareRow({ ...ink, unit: 'мкл', reserve: '0', reserved_first: '0' }, false)
  setTotal(row, '999999999999,9999')
  assert.equal(split(row).free, '999999999999.9999')
  setTotal(row, '0.0001')
  changeUnit(row, 'л')
  assert.equal(row.total, '0,0000000001')
  assert.equal(split(row).free, '0.0001')
  setTotal(row, '0')
  assert.equal(split(row).free, '0')
})
