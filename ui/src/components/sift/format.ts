import { UNTRACKED } from "@/lib/data/batches"

export const formatPercent = (rate: number) => `${Math.round(rate * 100)}%`

// UTC because sift records UTC and the date filter compares UTC days.
const DAY = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
})

/** "Dec 12" */
export const formatDay = (isoTime: string) => DAY.format(new Date(isoTime))

/** "Dec 12, 09:15 UTC", or "Dec 12, 09:15:08 UTC". Takes an ISO time in UTC. */
export function formatDayTime(
  isoTime: string,
  { hasSeconds = false }: { hasSeconds?: boolean } = {}
): string {
  const end = (hasSeconds ? "YYYY-MM-DDTHH:MM:SS" : "YYYY-MM-DDTHH:MM").length
  return `${formatDay(isoTime)}, ${isoTime.slice("YYYY-MM-DDT".length, end)} UTC`
}

/** The random tail of a batch id; its first part repeats the start time. */
export const shortBatchId = (batchId: string) =>
  batchId.slice(batchId.lastIndexOf("-") + 1)

export const batchLabel = (batchId: string) =>
  batchId === UNTRACKED ? UNTRACKED : `batch ${shortBatchId(batchId)}`

/** For trials whose grading ended in an error. */
export const gradingErrors = (count: number) =>
  `${count} grading ${count === 1 ? "error" : "errors"}`
