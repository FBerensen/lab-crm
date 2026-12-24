import { afterEach, test } from 'node:test'
import assert from 'node:assert/strict'
import { fetchApi, loadError, loadSession, postApi, session } from '../src/services/api.js'

const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
  session.value = null
  loadError.value = ''
})

test('POST uses the masked session token and same-origin credentials', async () => {
  globalThis.fetch = async () => Response.json({ authenticated: true, csrf_token: 'masked' })
  await loadSession()
  globalThis.fetch = async (endpoint, options) => {
    assert.equal(endpoint, '/api/equipment/')
    assert.equal(options.method, 'POST')
    assert.equal(options.mode, 'same-origin')
    assert.equal(options.credentials, 'same-origin')
    assert.equal(options.headers['X-CSRFToken'], 'masked')
    assert.equal(options.headers['Content-Type'], 'application/json')
    assert.deepEqual(JSON.parse(options.body), { id: 1 })
    return Response.json({ status: 'booked' })
  }
  assert.equal((await postApi('/api/equipment/', { id: 1 })).status, 'booked')
})

test('an expired session removes employee details and prevents further writes', async () => {
  session.value = { authenticated: true, login_url: '/admin/login/', username: 'test', csrf_token: 'old' }
  globalThis.fetch = async () => Response.json({ error: 'Истекла сессия' }, { status: 401 })
  await assert.rejects(fetchApi('/api/warehouse/'), /Истекла сессия/)
  assert.deepEqual(session.value, { authenticated: false, login_url: '/admin/login/' })
  await assert.rejects(postApi('/api/equipment/', {}), /Войдите/)
})

test('invalid input preserves the form session and displays the server message', async () => {
  session.value = { authenticated: true, csrf_token: 'masked' }
  globalThis.fetch = async () => Response.json({ error: 'Прибор недоступен' }, { status: 400 })
  await assert.rejects(postApi('/api/equipment/', {}), /Прибор недоступен/)
  assert.equal(session.value.authenticated, true)
  assert.equal(loadError.value, '')
})

test('network and non-JSON responses show an error instead of empty records', async () => {
  globalThis.fetch = async () => { throw new TypeError('network') }
  await loadSession()
  assert.match(loadError.value, /Нет связи/)
  globalThis.fetch = async () => new Response('<html>error</html>', { status: 502 })
  await assert.rejects(fetchApi('/api/samples/'), /Сервер/)
  assert.match(loadError.value, /Сервер/)
})

test('file uploads let the browser supply the multipart boundary', async () => {
  session.value = { authenticated: true, csrf_token: 'masked' }
  const form = new FormData()
  form.set('version', '2')
  globalThis.fetch = async (_, options) => {
    assert.equal(options.body, form)
    assert.equal(options.headers['X-CSRFToken'], 'masked')
    assert.equal(options.headers['Content-Type'], undefined)
    return Response.json({ id: 2 })
  }
  assert.equal((await postApi('/api/documents/', form)).id, 2)
})
