export const endpoint = '/api/equipment/'
export const states = { active: 'Идёт сейчас', planned: 'Предстоит', ended: 'Завершена' }

export function scheduleUrl({ section, day, days, instrument, activity, page = 1, servicePage = 1 }) {
  const params = new URLSearchParams()
  if (section) params.set('section', section)
  if (day) params.set('day', day)
  if (days > 1) params.set('days', days)
  if (instrument) params.set('instrument', instrument)
  if (activity) params.set('activity', activity)
  if (page > 1) params.set('page', page)
  if (servicePage > 1) params.set('service_page', servicePage)
  return endpoint + '?' + params
}

// Сервер уже передал местное время лаборатории с часовым смещением.
// Для подписей сохраняем местные часы даже в браузере из другого часового пояса.
export const dayOf = value => value.slice(0, 10)
export const clock = value => value.slice(11, 16)
export const dateText = value => dayOf(value).split('-').reverse().join('.')
export const initials = name => name.trim().split(/\s+/).slice(0, 2).map(s => s[0]).join('').toUpperCase()
export const instrumentTitle = item => item.name === item.code ? item.name : item.name + ' · ' + item.code

export function suggestedStart(day, now) {
  const morning = day + 'T09:00'
  if (day !== dayOf(now) || morning > now) return morning
  const nextHour = plusHour(now.slice(0, 14) + '00')
  return dayOf(nextHour) === day ? nextHour : now.slice(0, 16)
}

export function period(row) {
  const from = row.start_time
  const to = row.end_time
  return {
    dates: dayOf(from) === dayOf(to) ? dateText(from) : dateText(from) + ' – ' + dateText(to),
    times: clock(from) + ' – ' + clock(to),
  }
}

export function state(row, now) {
  if (Date.parse(row.end_time) <= Date.parse(now)) return 'ended'
  if (Date.parse(row.start_time) <= Date.parse(now)) return 'active'
  return 'planned'
}

// Арифметика значений полей datetime-local, без конвертации в системный часовой пояс.
export function plusMinutes(value, minutes) {
  if (!value || !Number.isInteger(minutes)) return ''
  const date = new Date(value.slice(0, 16) + ':00Z')
  date.setUTCMinutes(date.getUTCMinutes() + minutes)
  return date.getUTCFullYear() > 0 && date.getUTCFullYear() < 10000 ? date.toISOString().slice(0, 16) : ''
}

export const plusHour = value => plusMinutes(value, 60)
export const shiftDay = (day, offset) => dayOf(plusMinutes(day + 'T00:00', offset * 1440))

export function minutesBetween(start, end) {
  if (!start || !end) return 0
  const ms = value => Date.parse(value.slice(0, 16) + ':00Z')
  return (ms(end) - ms(start)) / 60000 || 0
}

export function daysInView(first, size) {
  return Array.from({ length: size }, (_, i) => shiftDay(first, i))
}

// Интервалы полуоткрытые. Запись до 00:00 не занимает следующий день.
export function dayEntries(bookings, day) {
  const midnight = day + 'T00:00'
  const next = shiftDay(day, 1) + 'T00:00'
  return bookings.filter(row => row.start_time.slice(0, 16) < next && row.end_time.slice(0, 16) > midnight)
    .map(row => ({
      ...row,
      from: row.start_time < midnight ? '00:00' : clock(row.start_time),
      to: row.end_time >= next ? '24:00' : clock(row.end_time),
    }))
}

// Для командной работы чужая запись не закрывает интервал.
export function nextStart(day, now, entries) {
  const initial = suggestedStart(day, now)
  let start = initial
  for (const row of entries) {
    if (row.activity && !row.mine) continue
    if (row.start_time.slice(0, 16) >= plusHour(start)) break
    if (row.end_time.slice(0, 16) > start) start = row.end_time.slice(0, 16)
  }
  return dayOf(start) === day ? start : initial
}

// Показываем свободные клетки только после получения всех страниц.
export async function readRange(fetchPage, filters) {
  const read = options => fetchPage(scheduleUrl(options), { silent: true })
  const first = await read(filters)
  const bookings = new Map()
  async function collect(data) {
    for (let page = 1; page <= data.pages; page++) {
      const current = page === 1 ? data : await read({ ...filters, day: data.day, page })
      for (const row of current.bookings) bookings.set(row.id, row)
    }
  }
  await collect(first)
  // Пока запущена предыдущая версия сервера, она возвращает только первый день.
  if (filters.days > 1 && !first.days) {
    for (const day of daysInView(first.day, filters.days).slice(1)) {
      await collect(await read({ ...filters, day, days: 1 }))
    }
  }
  return { ...first, page: 1, pages: 1, bookings: [...bookings.values()], total: bookings.size }
}
