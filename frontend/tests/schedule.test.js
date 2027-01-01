import test from 'node:test'
import assert from 'node:assert/strict'
import {
  dayEntries, daysInView, minutesBetween, nextStart, period, plusHour, plusMinutes,
  readRange, scheduleUrl, state, suggestedStart,
} from '../src/modules/equipment/schedule.js'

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

test('Неделя и длительность переходят через полночь и смену года', () => {
  const days = daysInView('2026-12-29', 7)
  assert.equal(days[3], '2027-01-01')
  assert.equal(days[6], '2027-01-04')
  const start = '2026-12-31T23:45'
  assert.equal(plusMinutes(start, 105), '2027-01-01T01:30')
  assert.equal(minutesBetween(start, '2027-01-01T01:30'), 105)
  assert.equal(plusMinutes('2028-02-28T23:30', 30), '2028-02-29T00:00')
})

test('Ночная бронь разбивается между ячейками без лишнего дня', () => {
  const parts = day => dayEntries([overnight], day).map(b => [b.from, b.to])
  assert.deepEqual(parts('2030-06-30'), [['23:30', '24:00']])
  assert.deepEqual(parts('2030-07-01'), [['00:00', '00:30']])
  assert.deepEqual(dayEntries([{ ...overnight, end_time: '2030-07-01T00:00:00+03:00' }], '2030-07-01'), [])
})

test('Начало учитывает свободное окно и допускает параллельную работу коллег', () => {
  const day = '2030-07-01'
  const now = '2030-06-30T12:15:00+03:00'
  const row = { start_time: day + 'T09:00', end_time: day + 'T10:30' }
  const later = { start_time: day + 'T11:30', end_time: day + 'T13:00' }
  assert.equal(nextStart(day, now, [row, later]), day + 'T10:30')
  assert.equal(nextStart(day, now, [{ ...row, activity: 'rna', mine: false }]), day + 'T09:00')
  assert.equal(nextStart(day, now, [{ ...row, activity: 'rna', mine: true }]), day + 'T10:30')
})

test('Недельная сетка учитывает брони за пределами первой страницы', async () => {
  const urls = []
  const data = await readRange(async url => {
    urls.push(url)
    return { day: '2030-06-30', days: 7, pages: 2, bookings: [{ id: urls.length }] }
  }, { day: 'today', days: 7, section: 'gels' })
  assert.deepEqual(data.bookings, [{ id: 1 }, { id: 2 }])
  assert.deepEqual(urls, ['/api/equipment/?section=gels&day=today&days=7',
    '/api/equipment/?section=gels&day=2030-06-30&days=7&page=2'])
})
