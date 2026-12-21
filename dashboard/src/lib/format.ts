/**
 * Dates and times as the design writes them ("21 Dec 2026", "21 Dec", "9:41 am"), in the
 * browser's own time zone.
 */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2026-12-21" (a run date, which has no time zone) or a moment, as a local calendar day. */
function day(value: string | Date): { date: number; month: string; year: number } {
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [year, month, date] = value.split('-').map(Number) as [number, number, number]
    return { date, month: MONTHS[month - 1] ?? '', year }
  }
  const moment = typeof value === 'string' ? new Date(value) : value
  return { date: moment.getDate(), month: MONTHS[moment.getMonth()] ?? '', year: moment.getFullYear() }
}

/** "2026-12-21": the local calendar day, as text that sorts in date order. */
export function isoDay(value: string | Date): string {
  const { date, month, year } = day(value)
  const number = String(MONTHS.indexOf(month) + 1).padStart(2, '0')
  return `${year}-${number}-${String(date).padStart(2, '0')}`
}

/** "21 Dec 2026" */
export function longDate(value: string | Date): string {
  const { date, month, year } = day(value)
  return `${date} ${month} ${year}`
}

/** "21 Dec" */
export function shortDate(value: string | Date): string {
  const { date, month } = day(value)
  return `${date} ${month}`
}

/** "9:41 am" */
export function time(value: string | Date): string {
  const moment = typeof value === 'string' ? new Date(value) : value
  const hours = moment.getHours()
  const minutes = String(moment.getMinutes()).padStart(2, '0')
  return `${hours % 12 || 12}:${minutes} ${hours < 12 ? 'am' : 'pm'}`
}

/** One noun with its count: plural(5, 'Draft') is "5 Drafts". */
export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`
}

/** "hand off" -> "Hand off" */
export function sentence(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1)
}
