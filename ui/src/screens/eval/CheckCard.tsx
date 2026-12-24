import { Check, CircleQuestionMark, Diamond, X } from "lucide-react"
import { Fragment, type ReactNode } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { CheckIcon } from "@/components/sift/CheckIcon"
import { gradingErrors } from "@/components/sift/format"
import { SplitBar } from "@/components/sift/SplitBar"
import { Tag } from "@/components/sift/Tag"
import { cn } from "@/lib/utils"

import type { ChainCheck, CheckResults } from "./checkResults"

/** Of `Results` with its counts on one line, so that a card keeps its height while it loads. */
const RESULTS_HEIGHT = 118

export function CheckCard({
  check: { name, type, layer, required, results },
  isLoading,
  hasCounts,
}: {
  check: ChainCheck
  isLoading: boolean
  /** The summary is there and is about this grader, so a check without results never ran. */
  hasCounts: boolean
}) {
  const hasNoResults = hasCounts && results === null
  return (
    <div className="flex h-full flex-col gap-4 rounded-sm border border-line bg-surface p-4 text-sm">
      <div className="flex items-center justify-between">
        <CheckIcon type={type} className="text-muted" />
        {required && <RequiredMark />}
      </div>
      <div className="flex flex-col items-start gap-2">
        <h3 className="font-mono text-base wrap-anywhere">
          {name.split(/(?<=_)/).map((part, index) => (
            <Fragment key={index}>
              {part}
              <wbr />
            </Fragment>
          ))}
        </h3>
        <Tag>{layer}</Tag>
      </div>
      {isLoading && <Skeleton shape="block" height={RESULTS_HEIGHT} />}
      {results && (
        <Results results={results} barsBlock="eval.lifecycle.check-bars" />
      )}
      {hasNoResults && <p className="text-muted">No results</p>}
    </div>
  )
}

function RequiredMark() {
  const label = "Required: failing this check settles the verdict"
  return (
    <span role="img" title={label} aria-label={label}>
      <Diamond aria-hidden className="size-4 fill-current" />
    </span>
  )
}

const RAN_ON =
  "Trials this check ran on, without those where an earlier required check had failed or could not be graded"

/** Failures first, as the large figure, over the trials counted. */
export function Results({
  results: { ran, passed, undecided, failed, errors },
  ranMeaning = RAN_ON,
  barsBlock,
}: {
  /** The name the prune panel hides the bars by. */
  barsBlock?: string
  results: CheckResults
  /** What `ran` counts, as the hover text of "of N". */
  ranMeaning?: string
}) {
  return (
    <>
      <p className="flex flex-wrap items-baseline gap-x-2.5">
        <X
          aria-hidden
          className={cn("size-5", failed > 0 ? "text-fail" : "text-muted")}
        />
        <span
          title={`${failed} failed`}
          className="text-[64px] leading-14 font-bold tracking-tighter"
        >
          {failed}
        </span>
        <span className="sr-only">failed</span>
        <span title={ranMeaning} className="font-mono text-muted">
          of {ran}
        </span>
      </p>
      <div data-block={barsBlock}>
        <SplitBar passed={passed} undecided={undecided} failed={failed} />
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-muted">
        <Count label="passed" count={passed}>
          <Check aria-hidden className="size-3 text-pass" />
        </Count>
        {undecided > 0 && (
          <Count label="undecided" count={undecided}>
            <CircleQuestionMark aria-hidden className="size-3 text-undecided" />
          </Count>
        )}
        {errors > 0 && <span>{gradingErrors(errors)}</span>}
      </div>
    </>
  )
}

/** A count behind the symbol that stands for its label. */
export function Count({
  label,
  count,
  children,
}: {
  label: string
  count: number
  children: ReactNode
}) {
  return (
    <span title={`${count} ${label}`} className="flex items-center gap-1.5">
      {children}
      {count}
      <span className="sr-only">{label}</span>
    </span>
  )
}
