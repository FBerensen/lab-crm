import { stages, formatTime } from './stages.js'

export const stageNames = Object.fromEntries(stages.map(s => [s.id, s.title]))
export const number = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 }).format
export const sum = counts => stages.reduce((total, stage) => total + counts[stage.id], 0)
export const share = (value, total) => total ? value * 100 / total : 0

export function periodLabel({ start, end }) {
  if (!start && !end) return 'За всё время'
  return [start && 'с ' + formatTime(start), end && 'по ' + formatTime(end)].filter(Boolean).join(' ')
}

export function mainStages(counts) {
  const max = Math.max(...stages.map(s => counts[s.id]))
  if (!max) return '—'
  return stages.filter(s => counts[s.id] === max).map(s => s.title).join(', ')
}

export function contribution(person, stage) {
  // Числитель и знаменатель относятся к одним и тем же личным отметкам.
  const solo = stage ? person.solo_stages[stage] : person.done - person.team
  const days = stage ? person.solo_stage_days[stage] : person.solo_days
  const all = stage ? person[stage] : person.done
  const volume = stage ? person.volume_solo[stage] : sum(person.volume_solo)
  const sharedVolume = stage ? person.volume_team[stage] : sum(person.volume_team)
  return { person, all, solo, team: all - solo, days, rate: days ? solo / days : null, volume, sharedVolume }
}

export function comparePeople(people, stage, sort, search) {
  const q = search.trim().toLocaleLowerCase('ru')
  return people.filter(p => (p.name + ' ' + p.username).toLocaleLowerCase('ru').includes(q))
    .map(p => contribution(p, stage))
    .filter(r => !stage || r.all || r.volume || r.sharedVolume)
    .sort((a, b) => (b[sort] ?? -1) - (a[sort] ?? -1) || b.days - a.days ||
      (a.person.name || a.person.username).localeCompare(b.person.name || b.person.username, 'ru'))
}
