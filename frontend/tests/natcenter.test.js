import { test } from 'node:test'
import assert from 'node:assert/strict'
import { completed, formatTime, locked, participants, stages, valueText } from '../src/modules/natcenter/stages.js'

test('only completed stages count toward sample progress', () => {
  const marks = Object.fromEntries(stages.map(s => [s.id, { status: 'pending' }]))
  assert.equal(completed(marks), 0)
  marks.extraction.status = 'failed'
  marks.measurement.status = 'done'
  assert.equal(completed(marks), 1)
  assert.equal(valueText('0.00'), '0,00 нг/мкл')
  assert.equal(valueText(null), '')
})

test('the recorder is credited only when participating', () => {
  const event = { actor: 'recorder', teammates: ['one', 'two'] }
  assert.deepEqual(participants(event), ['recorder', 'one', 'two'])
  assert.deepEqual(participants({ ...event, actor_participated: false }), ['one', 'two'])
  assert.deepEqual(participants({ actor: 'single' }), ['single'])
})

test('only correctable results are editable and lab timestamps preserve their offset', () => {
  assert.equal(locked({ legacy: true }), true)
  assert.equal(locked({ status: 'done' }), true)
  assert.equal(locked({ status: 'done', can_correct: true }), false)
  assert.equal(locked({ status: 'failed' }), false)
  assert.equal(formatTime('2026-01-02T00:02:03+03:00'), '02.01.2026 · 00:02')
  assert.equal(formatTime('2026-01-02'), '02.01.2026')
})
