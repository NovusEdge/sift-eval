/**
 * The filter bar's days as the server's time range: the same trials `filterByDates` keeps.
 *
 * Days are `YYYY-MM-DD` in UTC and both are included. The server leaves out a trial that
 * started at `until`, so the last day ends where the next one starts.
 */
export function startTimeRange(
  from: string | undefined,
  to: string | undefined
): { since?: string; until?: string } {
  return {
    ...(from && { since: startOfDay(from) }),
    ...(to && { until: startOfNextDay(to) }),
  }
}

function startOfDay(day: string): string {
  return `${day}T00:00:00Z`
}

function startOfNextDay(day: string): string {
  const date = new Date(startOfDay(day))
  // A day typed into the URL can be anything; the server's error names what it cannot read.
  if (Number.isNaN(date.getTime())) return day
  date.setUTCDate(date.getUTCDate() + 1)
  return startOfDay(date.toISOString().slice(0, "YYYY-MM-DD".length))
}
