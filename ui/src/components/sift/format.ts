import { type Batch, UNTRACKED } from "@/lib/data/batches"

export const formatPercent = (rate: number) => `${Math.round(rate * 100)}%`

// UTC because sift records UTC and the date filter compares UTC days.
const DAY = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
})

/** "Dec 12" */
export const formatDay = (isoTime: string) => DAY.format(new Date(isoTime))

/**
 * "Dec 12, 09:15 UTC", or "Dec 12, 09:15:08 UTC". Takes an ISO time in UTC. Leave the zone
 * out only where the text around it, such as a column's head, says UTC.
 */
export function formatDayTime(
  isoTime: string,
  {
    hasSeconds = false,
    hasZone = true,
  }: { hasSeconds?: boolean; hasZone?: boolean } = {}
): string {
  const end = (hasSeconds ? "YYYY-MM-DDTHH:MM:SS" : "YYYY-MM-DDTHH:MM").length
  const time = isoTime.slice("YYYY-MM-DDT".length, end)
  return `${formatDay(isoTime)}, ${time}${hasZone ? " UTC" : ""}`
}

/** "now", "4 min ago", "3 h ago", and the day once it is a day old. */
export function formatAgo(isoTime: string, now: number): string {
  const minutes = Math.floor((now - Date.parse(isoTime)) / 60_000)
  if (minutes < 1) return "now"
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`
  return formatDay(isoTime)
}

/** The random tail of a batch id; its first part repeats the start time. */
export const shortBatchId = (batchId: string) =>
  batchId.slice(batchId.lastIndexOf("-") + 1)

/** The name the batch was given, else its short id. */
export const batchLabel = (batchId: string, name?: string | null) =>
  batchId === UNTRACKED ? UNTRACKED : (name ?? `batch ${shortBatchId(batchId)}`)

export const shorten = (text: string, most: number) =>
  text.length <= most ? text : `${text.slice(0, Math.max(most - 1, 1))}…`

/** A batch in the picker. A search matches the whole label, so a name is found by itself. */
export function batchOption({
  id,
  startedAt,
  name,
}: Pick<Batch, "id" | "startedAt" | "name">) {
  const stamp = `${formatDayTime(startedAt)} · ${shortBatchId(id)}`
  return {
    value: id,
    label: name ? `${name} · ${stamp}` : stamp,
    batch: { name, stamp },
  }
}

/** For trials whose grading ended in an error. */
export const gradingErrors = (count: number) =>
  `${count} grading ${count === 1 ? "error" : "errors"}`

/** For trials that grading has not run on, and those whose run itself broke. */
export const withoutGrade = (count: number) => `${count} without a grade`
