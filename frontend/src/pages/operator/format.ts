export const number = (value: number) => value.toLocaleString()
export function duration(seconds: number) {
  if (seconds < 60) return Math.round(seconds) + 's'
  if (seconds < 3600) return Math.floor(seconds / 60) + 'm ' + Math.floor(seconds % 60) + 's'
  return Math.floor(seconds / 3600) + 'h ' + Math.floor(seconds % 3600 / 60) + 'm'
}
export const date = (value: string | null) => value ? new Date(value).toLocaleDateString(undefined,
  { year: 'numeric', month: 'short', day: 'numeric' }) : 'Never'
