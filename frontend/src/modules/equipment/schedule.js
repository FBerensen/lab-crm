export const endpoint = '/api/equipment/'

export function scheduleUrl({ section, day, instrument, activity, page = 1, servicePage = 1 }) {
  const params = new URLSearchParams()
  if (section) params.set('section', section)
  if (day) params.set('day', day)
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
export function plusHour(value) {
  if (!value) return ''
  const date = new Date(value.slice(0, 16) + ':00Z')
  date.setUTCHours(date.getUTCHours() + 1)
  return Number.isNaN(date.valueOf()) ? '' : date.toISOString().slice(0, 16)
}
