import type { PagePick, TrialVerdict } from "@/lib/api"

import { Tag } from "./Tag"
import { VERDICT_LABEL, VerdictMark } from "./VerdictMark"

const isVerdict = (value: string | null | undefined): value is TrialVerdict =>
  value != null && value in VERDICT_LABEL

/** What a person picked on a page, as it was sent: later grades do not change a mark. */
export function PickTags({
  picks,
  most = picks.length,
}: {
  picks: readonly PagePick[]
  /** The rest are counted. */
  most?: number
}) {
  if (picks.length === 0) return null
  const more = picks.length - most
  return (
    <span className="flex flex-wrap gap-1.5">
      {picks.slice(0, most).map((pick, index) => (
        <PickTag key={index} pick={pick} />
      ))}
      {more > 0 && <Tag className="rounded-full">{more} more</Tag>}
    </span>
  )
}

function PickTag({ pick: { title, detail, trials } }: { pick: PagePick }) {
  const verdicts = new Set(
    trials.map(({ verdict }) => verdict).filter(isVerdict)
  )
  return (
    <Tag
      title={detail ? `${title}, ${detail}` : title}
      className="max-w-full gap-1.5 rounded-full font-sans"
    >
      {[...verdicts].map((verdict) => (
        <VerdictMark key={verdict} verdict={verdict} size={10} />
      ))}
      <span className="truncate">{title}</span>
    </Tag>
  )
}
