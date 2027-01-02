import test from 'node:test'
import assert from 'node:assert/strict'
import { reactive } from 'vue'
import { parseClock, useBookingTime } from '../src/modules/equipment/bookingTime.js'

test('Часы и минуты можно набрать вручную с двоеточием и без него', () => {
  for (const [input, expected] of Object.entries({
    '0': '00:00', '9': '09:00', '12': '12:00', '18': '18:00', '915': '09:15',
    '0915': '09:15', '9:15': '09:15', '09.15': '09:15', '23:59': '23:59',
  })) assert.equal(parseClock(input), expected)
  for (const value of ['', ' ', '-1', '24', '9:', '11:6', '12:60', '24:00', '9999', '9а30', '12:30:45']) {
    assert.equal(parseClock(value), '', value)
  }
})

test('При ручном вводе окончания исправление начала меняет только длительность', () => {
  const time = useBookingTime('2030-05-06T09:00')
  const payload = reactive({ start_time: time.startTime, end_time: time.endTime })
  time.setEnd('1043')
  time.from.value = '9:17'
  assert.equal(time.duration.value, 86)
  assert.deepEqual(JSON.parse(JSON.stringify(payload)), {
    start_time: '2030-05-06T09:17', end_time: '2030-05-06T10:43',
  })
  time.from.value = '1043'
  assert.equal(time.duration.value, '')
  time.from.value = '11'
  assert.equal(time.duration.value, '')
  time.setEnd('1264')
  assert.equal(time.endTime.value, '')
  time.day.value = ''
  assert.equal(time.startTime.value, '')
})

test('Длительность и дата окончания учитывают смену суток и года', () => {
  const time = useBookingTime('2030-12-31T09:00')
  time.setDuration(105)
  time.from.value = '2330'
  assert.equal(time.endTime.value, '2031-01-01T01:15')
  assert.equal(time.endDate.value, '2031-01-01')
  time.setEnd('0020')
  assert.equal(time.duration.value, 50)
  time.chooseEndDate(null)
  assert.equal(time.duration.value, '')
  time.chooseEndDate('2031-01-02')
  assert.equal(time.duration.value, 1490)
  time.setDuration(10)
  assert.equal(time.endDate.value, null)
  assert.equal(time.endTime.value, '2030-12-31T23:40')
})

test('Ручной ввод до полуночи не добавляет сутки, явная дата имеет приоритет', () => {
  const time = useBookingTime('2030-12-31T23:30')
  for (const text of ['2', '23', '234', '2345']) time.setEnd(text)
  assert.equal(time.duration.value, 15)
  time.chooseEndDate('2031-01-01')
  time.setEnd('2350')
  assert.equal(time.duration.value, 1460)
})
