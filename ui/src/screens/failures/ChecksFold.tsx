import { VerdictMark } from "@/components/sift/VerdictMark"
import type { CheckResult } from "@/lib/api"
import { cn } from "@/lib/utils"

import { Fold } from "./Fold"
import { overlayCalls, shortPath } from "./overlayCalls"
import { VERDICT_TEXT } from "./trialText"

export function ChecksFold({ checks }: { checks: CheckResult[] }) {
  return (
    <Fold
      title="Checks"
      summary={checks.length || "none ran"}
      isInitiallyOpen={checks.length > 0}
    >
      {checks.length > 0 ? (
        <ul className="flex flex-col gap-4 font-mono">
          {checks.map((check) => (
            <Check key={check.name} check={check} />
          ))}
        </ul>
      ) : null}
    </Fold>
  )
}

function Check({
  check: { name, verdict, counted, notes, details },
}: {
  check: CheckResult
}) {
  const wasSkipped = verdict === "skipped"
  const outcome = VERDICT_TEXT[verdict]
  const calls = overlayCalls(details)
  return (
    <li className="flex flex-col gap-1">
      <div className="flex items-center gap-3">
        <span aria-hidden className={cn("flex", !counted && "opacity-50")}>
          <VerdictMark verdict={wasSkipped ? "ungraded" : verdict} size={10} />
        </span>
        <span className={cn("min-w-0 truncate", !counted && "text-muted")}>
          {name}
        </span>
        <span className="ml-auto text-xs whitespace-nowrap text-muted">
          {counted || wasSkipped ? outcome : `${outcome} · not counted`}
        </span>
      </div>
      {/* The notes of an overlay guard say the same calls in one long sentence. */}
      {calls ? (
        <div className="flex flex-col gap-1 pl-[22px] text-xs text-muted">
          <p className="font-sans">
            The agent named the folder that holds the hidden tests:
          </p>
          <ul className="flex flex-col gap-0.5">
            {calls.map(({ turn, tool, paths }) =>
              paths.map((path) => (
                <li key={`${turn} ${tool} ${path}`} className="flex gap-3">
                  <span className="whitespace-nowrap">turn {turn}</span>
                  <span className="whitespace-nowrap text-text">{tool}</span>
                  <span title={path} className="min-w-0 truncate">
                    {shortPath(path)}
                  </span>
                </li>
              ))
            )}
          </ul>
        </div>
      ) : (
        notes && (
          <p className="pl-[22px] font-sans text-xs break-words whitespace-pre-wrap text-muted">
            {notes}
          </p>
        )
      )}
    </li>
  )
}
