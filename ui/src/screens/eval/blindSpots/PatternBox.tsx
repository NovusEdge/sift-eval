import { TriangleAlert } from "lucide-react"
import { useEffect, useId, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { hasWildcard, refusalMessage } from "@/lib/data/behaviourPattern"
import { printable } from "@/lib/data/undecided"
import { cn } from "@/lib/utils"

import type { GraderCheck } from "./CheckOption"
import { CheckPicker } from "./CheckPicker"
import type { FocusRequest } from "./focusRequest"
import type { DecisionChoice } from "./useDecisionActions"
import type { useCoverage } from "./useCoverage"

const PAUSE_MS = 300
const HINT =
  "Matched against a whole behaviour, such as file:app/**. ** matches anything. " +
  "* and ? stay within one folder or file name. Everything else is read as written."

/**
 * One decision for every behaviour a pattern matches, with what it would cover. The typed
 * text stays in here, so that a key press does not draw the table again.
 */
export function PatternBox({
  asked,
  onAsk,
  coverage,
  onThisPage,
  checks,
  problem,
  disabled,
  failures,
  focusRequest,
  onSettle,
}: {
  /** The pattern `coverage` answers for. */
  asked: string
  /** Given the text once typing pauses, and "" as soon as it changes. */
  onAsk: (pattern: string) => void
  coverage: ReturnType<typeof useCoverage>
  /** The covered lines this page shows; null when no other page holds any. */
  onThisPage: number | null
  checks: GraderCheck[] | null
  problem: string | null
  disabled: boolean
  /** Why the last save of a behaviour or pattern failed. */
  failures: ReadonlyMap<string, string>
  /** Each new object moves the focus to the field. */
  focusRequest: FocusRequest | null
  /** True once the decision is saved. */
  onSettle: (pattern: string, choice: DecisionChoice) => Promise<boolean>
}) {
  const [text, setText] = useState("")
  useEffect(() => {
    const timer = setTimeout(() => onAsk(text), PAUSE_MS)
    return () => clearTimeout(timer)
  }, [text, onAsk])
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (focusRequest?.isWanted()) input.current?.focus({ preventScroll: true })
  }, [focusRequest])
  const refusalId = useId()

  const refusal = refusalMessage(text)
  // An answer for an earlier text says nothing about this one.
  const isCurrent = asked === text && text !== ""
  const covered = isCurrent ? coverage.covered : null
  const count = covered?.behaviours.size
  const isOff = disabled || !count
  const serverMessage =
    (isCurrent ? coverage.problem : null) ?? failures.get(text)

  async function settle(choice: DecisionChoice) {
    if (await onSettle(text, choice)) {
      setText((now) => (now === text ? "" : now))
    }
  }

  return (
    <div data-block="blind.pattern-box" className="flex flex-col gap-2">
      <div className="flex min-h-9 flex-wrap items-center gap-3">
        <input
          ref={input}
          value={text}
          onChange={(event) => {
            setText(event.target.value)
            onAsk("")
          }}
          disabled={disabled}
          placeholder="file:app/**"
          title={HINT}
          aria-label="Pattern of behaviours"
          aria-invalid={refusal !== null}
          aria-describedby={refusal ? refusalId : undefined}
          spellCheck={false}
          autoCapitalize="off"
          autoComplete="off"
          className={cn(
            "h-9 w-80 rounded-sm border border-line bg-transparent px-3 font-mono outline-ring",
            "placeholder:text-muted focus-visible:outline-1 disabled:opacity-50",
            refusal && "border-undecided outline-undecided"
          )}
        />
        <span aria-live="polite" className="min-w-0 flex-1">
          {refusal ? (
            <span id={refusalId}>
              <Caution>{refusal}</Caution>
            </span>
          ) : count !== undefined ? (
            <span title="Over every saved trial, whatever the filters are.">
              {coverText(count, covered?.trials ?? 0)}
              {onThisPage !== null && `, ${onThisPage} on this page`}
            </span>
          ) : (
            // The server reads every trial for this, which takes a moment on a large eval.
            text !== "" &&
            !serverMessage && <span className="text-muted">counting…</span>
          )}
        </span>
        <span className="flex gap-2">
          <Button
            variant="outline"
            title="Ignore: this does not matter for the eval"
            disabled={isOff}
            onClick={() => void settle({ ignored: true })}
          >
            Ignore
          </Button>
          <CheckPicker
            isWorded
            name={printable(text) || "the pattern"}
            checks={checks}
            problem={problem}
            disabled={isOff}
            onPick={(check) => void settle({ check })}
          />
        </span>
      </div>
      {/* Keeps its height when empty, so that typing does not move the table. */}
      <div className="min-h-5 text-xs">
        {serverMessage ? (
          <p role="alert" className="break-words">
            {printable(serverMessage)}
          </p>
        ) : (
          !refusal &&
          hasWildcard(text) && (
            <Caution>
              Also covers matching files and tools that no trial has touched
              yet.
            </Caution>
          )
        )}
      </div>
    </div>
  )
}

function coverText(lines: number, trials: number): string {
  if (lines === 0) return "covers no line"
  // A trial in two of the lines would count twice in a sum, so several lines get none.
  if (lines > 1) return `covers ${lines} lines`
  return `covers 1 line, ${trials === 1 ? "1 trial" : `${trials} trials`}`
}

function Caution({ children }: { children: string }) {
  return (
    <span className="inline-flex items-center gap-2 align-top">
      <TriangleAlert
        role="img"
        aria-label="Warning"
        className="size-4 shrink-0 text-undecided"
      />
      {children}
    </span>
  )
}
