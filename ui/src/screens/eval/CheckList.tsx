import { Skeleton } from "@/components/fabricui/skeleton"
import { gradingErrors } from "@/components/sift/format"
import { Tag } from "@/components/sift/Tag"
import { VerdictMark } from "@/components/sift/VerdictMark"
import { pickable } from "@/composer/pickable"
import { countPick } from "@/composer/picks"
import { cn } from "@/lib/utils"

import {
  type ChainCheck,
  type CheckResults,
  type OutcomeBracket,
  RAN_ON,
  REQUIRED_MEANING,
} from "./checkResults"

/** The types sift registers. A suite can add its own checkers, which are named as they are. */
const RUNS = new Map([
  ["command", "runs a command"],
  ["exec", "runs a script"],
  ["test_truth", "runs hidden tests"],
  ["own_tests", "runs the agent's tests"],
  ["diff_guard", "runs diff guard"],
  ["overlay_guard", "runs overlay guard"],
  ["eval_guard", "runs eval guard"],
  ["output", "runs an output check"],
  ["trajectory", "runs a trajectory check"],
  ["decision_model", "runs a decision model"],
  ["ael", "runs ael"],
])

const LOOKS_AT = new Map([
  ["outcome", "looks at the result"],
  ["behavior", "looks at what the agent did"],
  ["runtime", "looks at the run"],
])

/** A line through the numbers, which the first and last rows cut at their number's middle. */
const JOINED =
  "before:absolute before:inset-y-0 before:left-3 before:border-l before:border-muted"

/** The grader's checks in run order, with how many trials each failed. */
export function CheckList({
  checks,
  brackets,
  isLoading,
  hasCounts,
}: {
  checks: ChainCheck[]
  /** One for each check, in the same order. */
  brackets: (OutcomeBracket | null)[]
  isLoading: boolean
  /** The summary is there and is about this grader, so a check without results never ran. */
  hasCounts: boolean
}) {
  return (
    <ol
      aria-label="Checks in run order"
      className="rounded-xl border border-line bg-surface px-4 py-2 text-sm"
    >
      {checks.map((check, index) => (
        <li key={check.name} className="relative">
          {brackets[index] && <Bracket {...brackets[index]} />}
          {brackets[index]?.isFirst && (
            <p
              className={cn(
                "relative pt-2 pl-9 text-xs text-muted",
                // The line through the numbers goes on past the label.
                index > 0 &&
                  "before:absolute before:inset-y-0 before:left-3 before:border-l before:border-muted"
              )}
            >
              <span className="sr-only">Outcome </span>
              <span className="font-mono text-text">
                {brackets[index].name}
              </span>{" "}
              · {brackets[index].kind}
            </p>
          )}
          <div
            {...pickable(`check:${check.name}`, () =>
              countPick("check", check.name, { failed: check.results?.failed })
            )}
            className={cn(
              "relative grid min-h-16 grid-cols-[24px_1fr_auto] items-center gap-x-3 py-2",
              JOINED,
              index === 0 && "before:top-1/2",
              index === checks.length - 1 && "before:bottom-1/2",
              checks.length === 1 && "before:hidden"
            )}
          >
            <span
              aria-hidden
              className="relative flex size-6 items-center justify-center rounded-full border border-line bg-surface font-mono text-xs text-muted"
            >
              {index + 1}
            </span>
            <div className="min-w-0">
              <p className="flex flex-wrap items-center gap-2">
                <span className="font-mono wrap-anywhere">{check.name}</span>
                {check.required && (
                  <Tag
                    title={REQUIRED_MEANING}
                    className="border-muted py-0 text-text"
                  >
                    required
                  </Tag>
                )}
              </p>
              <p className="text-xs text-muted">
                {RUNS.get(check.type) ?? `runs ${check.type}`} ·{" "}
                {LOOKS_AT.get(check.layer) ?? check.layer}
              </p>
            </div>
            <div className="flex flex-col items-end gap-1 font-mono text-xs whitespace-nowrap">
              {isLoading ? (
                <div className="w-20">
                  <Skeleton shape="block" height={16} className="rounded-sm" />
                </div>
              ) : check.results ? (
                <Figures results={check.results} />
              ) : (
                <span className="text-muted">
                  {hasCounts ? "no results" : "?"}
                </span>
              )}
            </div>
          </div>
        </li>
      ))}
    </ol>
  )
}

/** The part of an outcome's bracket beside one check, in the list's left margin. */
function Bracket({ isFirst, isLast }: OutcomeBracket) {
  return (
    <span
      aria-hidden
      className={cn(
        "absolute inset-y-0 -left-2 w-1.5 border-l border-muted",
        isFirst && "top-3 rounded-tl-sm border-t",
        isLast && "bottom-3 rounded-bl-sm border-b"
      )}
    />
  )
}

function Figures({
  results: { ran, passed, undecided, failed, errors },
}: {
  results: CheckResults
}) {
  return (
    <>
      <p className="flex items-center gap-2">
        {failed > 0 && (
          <span aria-hidden className="flex">
            <VerdictMark verdict="fail" size={10} />
          </span>
        )}
        <span title={`${failed} failed · ${passed} passed`}>
          {failed}
          <span className="sr-only"> failed</span>
        </span>
        <span title={RAN_ON} className="text-muted">
          of {ran}
        </span>
      </p>
      {undecided > 0 && (
        <p className="flex items-center gap-2 text-muted">
          <span aria-hidden className="flex">
            <VerdictMark verdict="uncertain" size={10} />
          </span>
          {undecided} undecided
        </p>
      )}
      {errors > 0 && <p className="text-muted">{gradingErrors(errors)}</p>}
    </>
  )
}
