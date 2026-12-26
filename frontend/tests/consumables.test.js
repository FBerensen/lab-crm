import { test } from 'node:test'
import assert from 'node:assert/strict'
import { asCount, prepareRow, quantity, setTotal, split } from '../src/modules/worklog/consumables.js'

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
