import test from 'node:test'
import assert from 'node:assert/strict'
import { layout, packDots, printerFile, sizes } from '../src/modules/microplants/thermal.js'

test('Размеры TE200 в целых точках, у QR есть место для тихой зоны и подписи', () => {
  for (const [width, height] of [...sizes, [55, 25], [108, 100]]) {
    const { w, h, top, left, edge, scale } = layout(width, height, 45)
    assert.equal(w, width * 8)
    assert.equal(h, height * 8)
    assert.ok(scale >= 3 && Number.isInteger(scale))
    assert.ok(top >= 0 && top + edge <= h)
    assert.ok(w - left - edge >= 96)
    assert.equal(edge, 45 * scale)
  }
  assert.throws(() => layout(30, 20, 85), /крупную/)
})

test('У поля размера этикетки и зазора есть пределы', () => {
  for (const args of [[0, 40], [109, 20], [58, 12], [58, 101], [42.5, 28], ['58', 30]]) {
    assert.throws(() => layout(...args, 45))
  }
  for (const gap of [-1, 2.5, 11, 'GAP']) assert.throws(() => printerFile([], 58, 40, gap))
})

test('BITMAP TE200 использует ноль для чёрного и старший бит первым', () => {
  const values = [0, 0, 255, 0, 255, 255, 0, 255, 255, 255, 255, 255, 255, 255, 255, 255]
  const data = Uint8ClampedArray.from(values.flatMap(x => [x, x, x, 255]))
  assert.deepEqual([...packDots(data)], [0b00101101, 255])
  assert.throws(() => packDots(new Uint8Array(31)))
})

function image(gray) {
  return {
    width: 464, height: 320,
    getContext() { return { getImageData: () => ({ data: new Uint8ClampedArray(464 * 320 * 4).fill(gray) }) } },
  }
}

test('В TSPL один буфер на этикетку, размер в байтах и по одной копии', async () => {
  const job = printerFile([image(0), image(255)], 58, 40, 2)
  const commands = Buffer.from(await job.arrayBuffer()).toString('latin1')
  const header = 'SIZE 58 mm,40 mm\r\nGAP 2 mm,0 mm\r\nDIRECTION 1\r\nREFERENCE 0,0\r\n'
  const page = byte => 'CLS\r\nBITMAP 0,0,58,320,0,' + byte.repeat(58 * 320) + '\r\nPRINT 1,1\r\n'
  assert.equal(commands, header + page('\0') + page('\xff'))
  assert.throws(() => printerFile([image(1)], 40, 30, 2))
})
