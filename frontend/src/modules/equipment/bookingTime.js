import { computed, ref, watch } from 'vue'
import { clock, dayOf, minutesBetween, plusMinutes, shiftDay } from './schedule.js'

// На цифровой клавиатуре телефона может не быть двоеточия.
export function parseClock(text) {
  const match = /^(\d{1,2})(?:[:.]?(\d{2}))?$/.exec(text.trim())
  if (!match || Number(match[1]) > 23 || Number(match[2]) > 59) return ''
  return match[1].padStart(2, '0') + ':' + (match[2] || '00')
}

function localTime(day, text) {
  const time = parseClock(text)
  return day && time ? day + 'T' + time : ''
}

export function useBookingTime(initial) {
  const day = ref(dayOf(initial))
  const from = ref(clock(initial))
  const until = ref('')
  const endDate = ref(null)
  const startTime = computed(() => localTime(day.value, from.value))
  const endTime = computed(() => localTime(endDate.value ?? day.value, until.value))
  const duration = computed(() => {
    const minutes = minutesBetween(startTime.value, endTime.value)
    return minutes > 0 ? minutes : ''
  })

  // После ручного ввода окончания изменение начала не сдвигает конец брони.
  let fixedMinutes = 60
  let autoOvernight = false
  function setDuration(minutes) {
    fixedMinutes = Number.isSafeInteger(minutes) && minutes > 0 ? minutes : null
    const end = fixedMinutes ? plusMinutes(startTime.value, fixedMinutes) : ''
    until.value = clock(end)
    endDate.value = end && dayOf(end) !== day.value ? dayOf(end) : null
    autoOvernight = !!endDate.value && fixedMinutes < 1440
  }
  function setEnd(value) {
    fixedMinutes = null
    until.value = value
    // Предложенный час с 23:30 заканчивается завтра, но 23:30–23:45 занимает 15 минут.
    if (autoOvernight && startTime.value && parseClock(value)) {
      endDate.value = parseClock(value) < clock(startTime.value) ? shiftDay(day.value, 1) : null
    }
  }
  function chooseEndDate(value) {
    fixedMinutes = null
    autoOvernight = false
    endDate.value = value
  }
  watch(startTime, value => {
    if (value && fixedMinutes) setDuration(fixedMinutes)
  }, { immediate: true, flush: 'sync' })

  return { day, from, until, endDate, startTime, endTime, duration, setDuration, setEnd, chooseEndDate }
}
