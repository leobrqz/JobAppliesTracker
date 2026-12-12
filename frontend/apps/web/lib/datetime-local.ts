/**
 * Helpers for `<input type="datetime-local">`.
 *
 * The API stores naive wall-clock datetimes. `Date.prototype.toISOString()`
 * converts to UTC, which shifted every history time by the local offset when
 * an entry was edited. These helpers keep the wall-clock value intact.
 */

function pad(value: number): string {
  return String(value).padStart(2, "0")
}

export function toDateTimeLocalValue(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ""
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function nowDateTimeLocalValue(): string {
  return toDateTimeLocalValue(new Date().toISOString())
}

export function todayDateValue(): string {
  return nowDateTimeLocalValue().slice(0, 10)
}

export function fromDateTimeLocalValue(value: string): string {
  if (!value) return value
  // datetime-local gives "YYYY-MM-DDTHH:mm"; the API accepts it as-is. Adding
  // seconds keeps older parsers happy without introducing a timezone suffix.
  return value.length === 16 ? `${value}:00` : value
}
