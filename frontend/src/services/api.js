import { shallowRef } from 'vue'

export const session = shallowRef(null)
export const loadError = shallowRef('')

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
    return await request(endpoint)
  } catch (error) {
    if (!silent) loadError.value = error.message
    throw error
  }
}

export async function loadSession() {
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
  return request(endpoint, {
    method: 'POST',
    headers,
    body: multipart ? body : JSON.stringify(body)
  })
}
