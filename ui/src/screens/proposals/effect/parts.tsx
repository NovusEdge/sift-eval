import type { ReactNode } from "react"

import { shortBatchId as shortTrialId } from "@/components/sift/format"
import { pickable } from "@/composer/pickable"
import { trialKey, trialPick } from "@/composer/picks"
import { Link, trialPath } from "@/lib/route"
import { cn } from "@/lib/utils"

import { verdictWord } from "./outcomes"

export const LINK =
  "rounded-sm underline decoration-muted underline-offset-3 outline-ring hover:decoration-text focus-visible:outline-2"

export function Section({
  title,
  detail,
  children,
}: {
  title: string
  /** Small and grey beside the title. */
  detail?: string
  children: ReactNode
}) {
  return (
    <section className="min-w-0 text-sm">
      <h2 className="mb-3 flex flex-wrap items-baseline gap-x-3 text-base font-medium wrap-anywhere">
        {title}
        {detail && (
          <span className="text-xs font-normal text-muted">{detail}</span>
        )}
      </h2>
      {children}
    </section>
  )
}

/** A verdict's colour and word. One that is neither pass nor fail has a dashed outline. */
export function Verdict({ verdict }: { verdict: string }) {
  return (
    <span className="flex items-center gap-2 font-mono">
      <span
        aria-hidden
        className={cn(
          "size-2.5 shrink-0 rounded-xs",
          verdict === "pass" && "bg-pass",
          verdict === "fail" && "bg-fail",
          verdict !== "pass" &&
            verdict !== "fail" &&
            "border border-dashed border-muted"
        )}
      />
      {verdictWord(verdict)}
    </span>
  )
}

type Trial = { task: string; config_slug: string; trial_id: string }

/** A link to a trial, named by task, config and the end of its id. */
export function TrialLink({
  trial,
  picksAs,
  className,
}: {
  trial: Trial
  /** What the page says of the trial, where the link is all there is to pick. */
  picksAs?: string
  className?: string
}) {
  return (
    <Link
      {...(picksAs &&
        pickable(`trial:${trialKey(trial)}:${picksAs}`, () =>
          trialPick(trial, picksAs)
        ))}
      to={trialPath(trial.task, trial.config_slug, trial.trial_id)}
      className={cn(LINK, "font-mono wrap-anywhere", className)}
    >
      {trial.task} · {trial.config_slug} · {shortTrialId(trial.trial_id)}
    </Link>
  )
}
