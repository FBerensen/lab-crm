export function quantity(value) {
  return String(value).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '').replace('.', ',')
}

export function asCount(value) {
  return /^[0-9]{1,12}$/.test(value) ? Number(value) : null
}

export function setTotal(row, value) {
  row.total = value
  row.fromReserve = String(Math.min(asCount(value) || 0, Math.floor(Number(row.reserved_first))))
}

export function prepareRow(row, fromSaved) {
  const item = { ...row, total: '', fromReserve: '0' }
  if (fromSaved || !row.counted) {
    item.total = String(Number(row.free) + Number(row.reserved))
    item.fromReserve = String(Number(row.reserved))
  } else if (row.suggested != null) {
    setTotal(item, row.suggested)
  }
  return item
}

export function split(row) {
  const total = asCount(row.total)
  const reserved = asCount(row.fromReserve)
  if (total == null || reserved == null || reserved > total || reserved > Number(row.reserve)) return null
  return { id: row.id, free: String(total - reserved), reserved: String(reserved) }
}
