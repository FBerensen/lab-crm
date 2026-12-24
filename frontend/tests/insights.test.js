import { test } from 'node:test'
import assert from 'node:assert/strict'
import { comparePeople, contribution, mainStages, periodLabel, share } from '../src/modules/natcenter/insights.js'

const empty = { germination: 0, fixation: 0, extraction: 0, measurement: 0 }
const first = {
  ...empty, name: 'Тест Первый', username: 'alpha',
  done: 8, team: 3, solo_days: 4, work_days: 8, fixation: 5, extraction: 3,
  solo_stages: { ...empty, fixation: 2, extraction: 3 },
  solo_stage_days: { ...empty, fixation: 2, extraction: 3 },
  volume_solo: empty, volume_team: { ...empty, measurement: 50 }
}
const second = {
  ...first, name: '', username: 'beta', done: 4, team: 0, solo_days: 1, fixation: 4, extraction: 0,
  solo_stages: { ...empty, fixation: 4 }, solo_stage_days: { ...empty, fixation: 1 },
  volume_solo: { ...empty, measurement: 2 }, volume_team: empty
}

test('pace uses days with individual marks, restricted to the selected stage', () => {
  assert.equal(contribution(first, '').rate, 1.25)
  assert.equal(contribution(first, 'fixation').rate, 1)
  assert.equal(contribution(first, 'extraction').days, 3)
  assert.equal(contribution(first, 'measurement').rate, null)
  assert.equal(contribution(first, 'measurement').sharedVolume, 50)
  assert.equal(contribution(first, 'measurement').volume, 0)
  assert.equal(contribution(first, '').team, 3)
})

test('filters and sort separate personal pace, participation and volumes without codes', () => {
  const people = [first, second]
  const order = (stage, sort, q = '') => comparePeople(people, stage, sort, q).map(r => r.person.username)
  assert.deepEqual(order('', 'all'), ['alpha', 'beta'])
  assert.deepEqual(order('fixation', 'rate'), ['beta', 'alpha'])
  assert.deepEqual(order('measurement', 'volume'), ['beta', 'alpha'])
  assert.deepEqual(order('extraction', 'solo'), ['alpha'])
  assert.deepEqual(order('', 'all', ' пеРВЫЙ  '), ['alpha'])
  assert.deepEqual(order('', 'all', 'Beta'), ['beta'])
  assert.deepEqual(order('germination', 'team'), [])
  assert.equal(people[0], first)
})

test('the most frequent stages include ties, and empty reports have no leader', () => {
  assert.equal(mainStages(first), 'Фиксация')
  assert.equal(mainStages({ ...first, extraction: 5 }), 'Фиксация, Выделение ДНК')
  assert.equal(mainStages(empty), '—')
  assert.equal(share(0, 0), 0)
  assert.equal(share(3, 5), 60)
  assert.equal(periodLabel({}), 'За всё время')
  assert.equal(periodLabel({ end: '2026-02-28' }), 'по 28.02.2026')
})
