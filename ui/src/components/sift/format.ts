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

/** The random tail of a batch id; its first part repeats the start time. */
export const batchLabel = (batchId: string) =>
  batchId === UNTRACKED ? UNTRACKED : `batch ${batchId.split("-").at(-1)}`
