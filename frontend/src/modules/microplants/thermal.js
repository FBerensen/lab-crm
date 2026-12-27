// TSC TE200 (203 dpi). Все координаты QR целочисленные, с полями в четыре модуля.
export const sizes = [[58, 40], [58, 30], [40, 30], [30, 20], [75, 50]]
export const dots = 8

export function layout(width, height, side) {
  if (!Number.isInteger(width) || width < 30 || width > 108 ||
      !Number.isInteger(height) || height < 20 || height > 100) {
    throw new Error('Укажите ширину от 30 до 108 и высоту от 20 до 100 мм целыми числами.')
  }
  const w = width * dots
  const h = height * dots
  const available = Math.min(h - 12, Math.floor(w * (w < 300 ? 0.58 : 0.54)))
  const scale = Math.floor(available / side)
  if (!Number.isInteger(scale) || scale < 3) {
    throw new Error('QR не помещается с достаточной чёткостью. Выберите более крупную этикетку.')
  }
  const edge = scale * side
  return { w, h, scale, edge, top: Math.floor((h - edge) / 2), left: 5 }
}

function textLine(ctx, text, x, y, width, maxSize, minSize, weight, mono = false) {
  let size = Math.floor(maxSize)
  const font = mono ? '"Courier New", monospace' : 'Arial, sans-serif'
  const value = String(text).replace(/\s+/g, ' ').trim()
  do {
    ctx.font = weight + ' ' + size + 'px ' + font
    if (ctx.measureText(value).width <= width) {
      ctx.fillText(value, x, Math.round(y))
      return false
    }
    size--
  } while (size >= minSize)
  if (mono) throw new Error('Серийный номер не помещается. Увеличьте ширину этикетки.')
  const chars = Array.from(value)
  while (chars.length && ctx.measureText(chars.join('') + '…').width > width) chars.pop()
  ctx.fillText(chars.join('') + '…', x, Math.round(y))
  return true
}

export function renderLabel(card, label, width, height) {
  const { w, h, scale, top, left, edge } = layout(width, height, label.modules.length)
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d', { alpha: false })
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, w, h)
  ctx.fillStyle = '#000'
  for (const [y, row] of label.modules.entries()) {
    for (let x = 0; x < row.length; x++) {
      if (row[x] === '1') ctx.fillRect(left + x * scale, top + y * scale, scale, scale)
    }
  }

  const x = left + edge
  const space = w - x - 10
  const block = Math.min(h - 20, space * 1.65, 350)
  const start = (h - block) / 2
  const clipped = []
  function line(text, ratio, font, min, strong = false, mono = false) {
    if (!text) return
    const limited = textLine(ctx, text, x, start + ratio * block, space,
      Math.max(min, Math.min(42, font * block)), min, strong ? 700 : 500, mono)
    if (limited) clipped.push(text)
  }
  ctx.textBaseline = 'middle'
  line(card.code, 0.13, 0.16, 13, true)
  line(card.crop, 0.34, 0.105, 12, true)
  line(card.variety, 0.51, 0.102, 12)
  line(card.catalogue && '№ ' + card.catalogue, 0.67, 0.086, 11)
  ctx.fillRect(x, Math.round(start + 0.78 * block), space, 2)
  line(label.serial, 0.9, 0.096, 10, true, true)

  // Один и тот же чёрно-белый макет для драйвера Windows, предпросмотра и TSPL.
  const data = ctx.getImageData(0, 0, w, h)
  for (let p = 0; p < data.data.length; p += 4) {
    const value = data.data[p] < 155 ? 0 : 255
    data.data[p] = data.data[p + 1] = data.data[p + 2] = value
  }
  ctx.putImageData(data, 0, 0)
  return { canvas, clipped }
}

export function packDots(rgba) {
  if (rgba.length % 32) throw new Error('Некорректная ширина изображения.')
  const result = new Uint8Array(rgba.length / 32)
  for (let i = 0; i < result.length; i++) {
    // BITMAP использует старший бит первым. Чёрному соответствует ноль.
    let byte = 0
    for (let bit = 0; bit < 8; bit++) byte = (byte << 1) | Number(rgba[i * 32 + bit * 4] >= 128)
    result[i] = byte
  }
  return result
}

export function printerFile(images, width, height, gap) {
  if (!Number.isInteger(gap) || gap < 0 || gap > 10) throw new Error('Укажите зазор от 0 до 10 мм.')
  const { w, h } = layout(width, height, 1)
  const chunks = [
    'SIZE ' + width + ' mm,' + height + ' mm\r\nGAP ' + gap + ' mm,0 mm\r\nDIRECTION 1\r\nREFERENCE 0,0\r\n',
  ]
  for (const canvas of images) {
    if (canvas.width !== w || canvas.height !== h) throw new Error('Размер изображения не совпадает с форматом.')
    const rgba = canvas.getContext('2d').getImageData(0, 0, w, h).data
    chunks.push('CLS\r\nBITMAP 0,0,' + width + ',' + h + ',0,', packDots(rgba), '\r\nPRINT 1,1\r\n')
  }
  return new Blob(chunks, { type: 'application/octet-stream' })
}

export function downloadJob(blob, serial) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = 'LabCRM-TE200-' + serial + '.prn'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 60000)
}

export async function printPages(images, width, height, frame) {
  layout(width, height, 1)
  const target = frame.contentWindow
  const doc = target.document
  const style = doc.createElement('style')
  style.textContent = '@page { size: ' + width + 'mm ' + height + 'mm; margin: 0; }' +
    'html,body{margin:0;padding:0;background:#fff}img{display:block;width:' + width + 'mm;height:' + height +
    'mm;break-inside:avoid;image-rendering:pixelated}img+img{break-before:page}'
  doc.head.replaceChildren(style)
  doc.title = 'LabCRM TSC TE200'
  const pages = images.map(canvas => {
    const image = doc.createElement('img')
    image.src = canvas.toDataURL('image/png')
    return image
  })
  doc.body.replaceChildren(...pages)
  await Promise.all(pages.map(page => page.decode()))
  if (!frame.isConnected) throw new Error('Окно печати закрыто.')
  target.focus()
  target.print()
}
