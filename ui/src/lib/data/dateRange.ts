const DAY_LENGTH = "YYYY-MM-DD".length

/**
 * The filter bar's days as the server's time range: the same trials `filterByDates` keeps.
 *
 * Days are `YYYY-MM-DD` in UTC and both are included. The server leaves out a trial that
 * started at `until`, so the last day ends where the next one starts.
 *
 * A day that does not exist, such as `2026-02-30` typed into the URL, is handed on unchanged,
 * and the server refuses it with an error that names it.
 */
export function startTimeRange(
  from: string | undefined,
  to: string | undefined
): { since?: string; until?: string } {
  return {
    ...(from && { since: isCalendarDay(from) ? startOfDay(from) : from }),
    ...(to && { until: isCalendarDay(to) ? startOfNextDay(to) : to }),
  }
}

/** Whether the text is a `YYYY-MM-DD` day that exists. */
export function isCalendarDay(text: string): boolean {
  const date = new Date(startOfDay(text))
  // Date accepts 30 February and moves it into March, so only a real day comes back the same.
  return !Number.isNaN(date.getTime()) && utcDay(date) === text
}

function startOfDay(day: string): string {
  return `${day}T00:00:00Z`
}

function startOfNextDay(day: string): string {
  const date = new Date(startOfDay(day))
  date.setUTCDate(date.getUTCDate() + 1)
  return startOfDay(utcDay(date))
}

function utcDay(date: Date): string {
  return date.toISOString().slice(0, DAY_LENGTH)
}
