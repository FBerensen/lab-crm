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

test('only concurrent identical reads share a request, never a mutable result', async () => {
  let requests = 0
  globalThis.fetch = async () => Response.json({ items: [++requests] })
  const [first, second, other] = await Promise.all([fetchApi('/a'), fetchApi('/a'), fetchApi('/b')])
  first.items.push(4)
  assert.deepEqual(second.items, [1])
  assert.deepEqual(other.items, [2])
  assert.deepEqual((await fetchApi('/a')).items, [3])
})

test('a session change or write prevents reuse of an earlier pending read', async () => {
  let requests = 0
  const { promise, resolve } = Promise.withResolvers()
  globalThis.fetch = async (_, options) => {
    if (options.method === 'POST') return Response.json({ ok: true })
    const version = ++requests
    await promise
    return Response.json({ version })
  }
  const first = fetchApi('/data')
  session.value = { authenticated: true, csrf_token: 'masked' }
  const next = fetchApi('/data')
  await postApi('/data', {})
  const last = fetchApi('/data')
  resolve()
  assert.deepEqual((await Promise.all([first, next, last])).map(r => r.version), [1, 2, 3])
})

test('a failed background read stays silent and can be retried', async () => {
  globalThis.fetch = async () => Response.json({ error: 'Ошибка чтения' }, { status: 500 })
  await assert.rejects(fetchApi('/a', { silent: true }), /Ошибка чтения/)
  assert.equal(loadError.value, '')
  await Promise.all([
    assert.rejects(fetchApi('/a', { silent: true }), /Ошибка чтения/),
    assert.rejects(fetchApi('/a'), /Ошибка чтения/)
  ])
  assert.equal(loadError.value, 'Ошибка чтения')
  globalThis.fetch = async () => Response.json({ ok: true })
  assert.ok((await fetchApi('/a')).ok)
})
