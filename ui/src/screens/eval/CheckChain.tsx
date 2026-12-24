import { Check, CircleQuestionMark, Diamond, MoveRight, X } from "lucide-react"
import { Fragment, type ReactNode } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { CheckIcon } from "@/components/sift/CheckIcon"
import { SplitBar } from "@/components/sift/SplitBar"
import { Tag } from "@/components/sift/Tag"
import type { EvalDefinition, Summary } from "@/lib/api"
import { useFilters } from "@/lib/filters"
import type { ApiState } from "@/lib/useApi"
import { cn } from "@/lib/utils"

import { type ChainCheck, checkChain, type CheckResults } from "./checkResults"

export function CheckChain({
  definition,
  summary,
}: {
  definition: EvalDefinition
  /** For the current filters. The chain shows without it, and only the counts wait. */
  summary: ApiState<Summary>
}) {
  const { data: counts, error, loading } = summary
  const { filters } = useFilters()
  const { graders, default_grader: shownName } = definition
  const grader = graders.find(({ name }) => name === shownName)
  const otherNames = graders
    .map(({ name }) => name)
    .filter((name) => name !== shownName)
  const checks = grader ? checkChain(grader, counts, filters) : []

  return (
    <section aria-labelledby="eval-checks" className="flex flex-col gap-4">
      <header className="flex flex-wrap items-baseline gap-x-4 gap-y-2 text-sm text-muted">
        <h2 id="eval-checks">Checks</h2>
        <span title="The default grader" className="font-mono text-text">
          {shownName}
        </span>
        {otherNames.length > 0 && (
          <p className="ml-auto">
            Other graders:{" "}
            <span className="font-mono">{otherNames.join(", ")}</span>
          </p>
        )}
      </header>
      {/* For reloads, such as after a filter change. On the first load the element arrives with
          its text, which screen readers may not announce. */}
      <p role="status" className="sr-only">
        {loading && "Loading counts"}
      </p>
      {error && !counts && (
        <p role="alert" className="text-sm">
          Could not load the counts:{" "}
          <span className="font-mono text-muted">{error.message}</span>
        </p>
      )}
      {grader && counts && counts.grader !== shownName && (
        <p className="text-sm text-muted">
          The server is showing grades from{" "}
          <span className="font-mono">{counts.grader}</span>, so this chain has
          no counts.
        </p>
      )}
      {checks.length > 0 ? (
        <ol
          aria-label="Checks in run order"
          aria-busy={loading}
          className="grid grid-cols-[repeat(auto-fill,minmax(13rem,1fr))] gap-x-10 gap-y-4"
        >
          {checks.map((check, index) => (
            <li key={check.name} className="relative">
              {index > 0 && (
                <MoveRight
                  aria-hidden
                  className="absolute top-1/2 right-full mr-2 size-6 -translate-y-1/2 text-muted"
                />
              )}
              <CheckCard
                check={check}
                isLoading={loading}
                hasCounts={counts?.grader === shownName}
              />
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-sm text-muted">
          {grader
            ? "This grader has no checks."
            : "The eval names this grader as its default but does not define it."}
        </p>
      )}
    </section>
  )
}

/** Of `Results` with its counts on one line, so that a card keeps its height while it loads. */
const RESULTS_HEIGHT = 118

function CheckCard({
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
    <div className="flex h-full flex-col gap-4 rounded-sm border border-line p-4 text-sm">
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
      {results && <Results results={results} />}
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

function Results({
  results: { ran, passed, undecided, failed, errors },
}: {
  results: CheckResults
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
        <span
          title="Trials this check ran on, without those where an earlier required check had failed or could not be graded"
          className="font-mono text-muted"
        >
          of {ran}
        </span>
      </p>
      <SplitBar passed={passed} undecided={undecided} failed={failed} />
      <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-muted">
        <Count label="passed" count={passed}>
          <Check aria-hidden className="size-3 text-pass" />
        </Count>
        {undecided > 0 && (
          <Count label="undecided" count={undecided}>
            <CircleQuestionMark aria-hidden className="size-3 text-undecided" />
          </Count>
        )}
        {errors > 0 && (
          <span>
            {errors} grading {errors === 1 ? "error" : "errors"}
          </span>
        )}
      </div>
    </>
  )
}

function Count({
  label,
  count,
  children,
}: {
  label: string
  count: number
  /** The symbol that stands for the label. */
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
