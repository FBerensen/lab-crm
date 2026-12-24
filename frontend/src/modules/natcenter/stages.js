export const stages = [
  { id: 'germination', title: 'Проращивание', filter: 'Не пророщены' },
  { id: 'fixation', title: 'Фиксация', filter: 'Не зафиксированы' },
  { id: 'extraction', title: 'Выделение ДНК', filter: 'ДНК не выделена' },
  { id: 'measurement', title: 'Концентрация', filter: 'Концентрация не измерена' }
]

export const statusLabels = { pending: 'Нет отметки', done: 'Выполнено', failed: 'Не удалось' }

export function formatTime(iso) {
  if (!iso) return ''
  const date = iso.slice(0, 10).split('-').reverse().join('.')
  return iso.length > 10 ? date + ' · ' + iso.slice(11, 16) : date
}

export function valueText(value) {
  return value == null ? '' : String(value).replace('.', ',') + ' нг/мкл'
}

export function completed(marks) {
  return stages.filter(stage => marks[stage.id].status === 'done').length
}

export function locked(mark) {
  return mark.legacy || (mark.status === 'done' && !mark.can_correct)
}

export function participants(event) {
  const author = event.actor && event.actor_participated !== false ? [event.actor] : []
  return [...author, ...(event.teammates || [])]
}
