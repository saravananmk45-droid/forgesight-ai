export function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

export function statusLabel(value: string) {
  return value.replaceAll('_', ' ')
}

export function hasAnyPermission(granted: string[], required: string[]) {
  if (!granted.length) return false
  return required.some(perm => granted.includes(perm))
}
