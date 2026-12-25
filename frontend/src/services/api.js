import { shallowRef } from 'vue'

export const session = shallowRef(null)
export const loadError = shallowRef('')
const pendingReads = new Map()

async function request(endpoint, options = {}) {
  let response
  try {
    response = await fetch(endpoint, {
      credentials: 'same-origin',
      mode: 'same-origin',
      ...options,
      headers: { Accept: 'application/json', ...options.headers }
    })
  } catch {
    throw new Error('Нет связи с сервером. Проверьте подключение.')
  }

  const data = await response.json().catch(() => null)
  if (response.status === 401 || data?.code === 'staff_required') {
    if (session.value) {
      session.value = { authenticated: false, login_url: session.value.login_url }
    }
  }
  if (!response.ok || !data) {
    const error = new Error(data?.error || 'Сервер не смог обработать запрос. Попробуйте ещё раз.')
    error.status = response.status
    error.data = data
    throw error
  }
  return data
}

export async function fetchApi(endpoint, { silent = false } = {}) {
  try {
    // Быстрые переходы между вкладками могут запрашивать одну сводку дважды.
    // Делим только незавершённое чтение в рамках одной сессии.
    const pending = pendingReads.get(endpoint)
    if (pending && pending.owner === session.value) return structuredClone(await pending.result)
    const entry = { owner: session.value, result: request(endpoint) }
    pendingReads.set(endpoint, entry)
    try {
      return await entry.result
    } finally {
      if (pendingReads.get(endpoint) === entry) pendingReads.delete(endpoint)
    }
  } catch (error) {
    if (!silent) loadError.value = error.message
    throw error
  }
}

export async function loadSession() {
  pendingReads.clear()
  loadError.value = ''
  try {
    session.value = await request('/api/session/')
  } catch (error) {
    session.value = null
    loadError.value = error.message
  }
}

export async function postApi(endpoint, body) {
  const token = session.value?.csrf_token
  if (!token) throw new Error('Войдите в систему.')
  const multipart = body instanceof FormData
  const headers = { 'X-CSRFToken': token }
  if (!multipart) headers['Content-Type'] = 'application/json'
  pendingReads.clear()
  try {
    return await request(endpoint, {
      method: 'POST',
      headers,
      body: multipart ? body : JSON.stringify(body)
    })
  } finally {
    // За время сохранения могли начаться чтения ещё не обновлённых данных.
    pendingReads.clear()
  }
}
