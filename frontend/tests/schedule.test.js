import test from 'node:test'
import assert from 'node:assert/strict'
import { period, plusHour, scheduleUrl, state, suggestedStart } from '../src/modules/equipment/schedule.js'

const overnight = {
  start_time: '2030-06-30T23:30:00+03:00',
  end_time: '2030-07-01T00:30:00+03:00',
}

test('Время лаборатории не зависит от настроек устройства, видны обе даты', () => {
  assert.deepEqual(period(overnight), { times: '23:30 – 00:30', dates: '30.06.2030 – 01.07.2030' })
  assert.equal(plusHour('2030-06-30T23:30'), '2030-07-01T00:30')
  assert.equal(plusHour('2030-12-31T23:00'), '2031-01-01T00:00')
  assert.equal(suggestedStart('2030-07-01', overnight.start_time), '2030-07-01T09:00')
  assert.equal(suggestedStart('2030-06-30', '2030-06-30T15:11:00+03:00'), '2030-06-30T16:00')
})

test('Текущая бронь включает начало и исключает окончание', () => {
  assert.equal(state(overnight, '2030-06-30T20:29:59Z'), 'planned')
  assert.equal(state(overnight, '2030-06-30T20:30:00Z'), 'active')
  assert.equal(state(overnight, overnight.end_time), 'ended')
})

test('Фильтры расписания отправляются вместе с номером страницы', () => {
  assert.equal(scheduleUrl({ section: 'pcr', day: '', instrument: '' }), '/api/equipment/?section=pcr')
  assert.equal(scheduleUrl({ section: 'gels', day: '2030-06-30', instrument: '10', page: 2 }),
    '/api/equipment/?section=gels&day=2030-06-30&instrument=10&page=2')
  assert.equal(scheduleUrl({ section: 'extraction', activity: 'rna' }), '/api/equipment/?section=extraction&activity=rna')
  assert.equal(scheduleUrl({ section: 'other', servicePage: 3 }), '/api/equipment/?section=other&service_page=3')
})
