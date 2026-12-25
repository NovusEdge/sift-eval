import { ChevronDown, Code, ListChecks, TextQuote, X } from "lucide-react"
import { type ReactNode, useState } from "react"

import { shortBatchId as shortTrialId } from "@/components/sift/format"
import { VerdictMark } from "@/components/sift/VerdictMark"
import {
  Attachment,
  AttachmentAction,
  AttachmentActions,
  AttachmentContent,
  AttachmentDescription,
  AttachmentMedia,
  AttachmentTitle,
} from "@/components/ui/attachment"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Popover,
  PopoverContent,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover"
import type { PagePick, TrialVerdict } from "@/lib/api"
import { cn } from "@/lib/utils"
import { verdictWord } from "@/screens/proposals/effect/outcomes"

import {
  type Chosen,
  isGone,
  keptTrials,
  type KnownTrials,
  shownDetail,
  trialKey,
} from "./picks"
import { showOnPage } from "./showOnPage"

const CHIPS_AT_FIRST = 4

/** What was picked, each with its trials to open and a way to take it out. */
export function PickChips({
  picks,
  known,
  onChange,
  first,
}: {
  picks: readonly Chosen[]
  known: KnownTrials
  onChange: (picks: readonly Chosen[]) => void
  /** A chip before the picks, which goes with the message without having been picked. */
  first?: ReactNode
}) {
  const [showsAll, setShowsAll] = useState(false)
  if (picks.length === 0 && !first) return null
  const shown = showsAll ? picks : picks.slice(0, CHIPS_AT_FIRST)
  const more = picks.length - shown.length
  return (
    <ul
      aria-label="Sent with the message"
      className="flex max-h-48 w-full flex-wrap items-center gap-1.5 overflow-y-auto"
    >
      {first && <li className="max-w-full min-w-0">{first}</li>}
      {shown.map((chosen) => (
        <li key={chosen.id} className="max-w-full min-w-0">
          <PickChip
            chosen={chosen}
            known={known}
            onRemove={() => onChange(picks.filter((one) => one !== chosen))}
            onLeaveOut={(leftOut) =>
              onChange(
                picks.map((one) =>
                  one === chosen ? { ...chosen, leftOut } : one
                )
              )
            }
          />
        </li>
      ))}
      {more > 0 && (
        <li>
          <Button variant="ghost" size="sm" onClick={() => setShowsAll(true)}>
            {more} more
          </Button>
        </li>
      )}
    </ul>
  )
}

function PickChip({
  chosen,
  known,
  onRemove,
  onLeaveOut,
}: {
  chosen: Chosen
  known: KnownTrials
  onRemove: () => void
  onLeaveOut: (leftOut: string[]) => void
}) {
  const { title } = chosen.pick
  const hasGone = isGone(chosen, known)
  return (
    <Attachment
      size="xs"
      className={cn(
        "min-w-0 flex-nowrap gap-0 rounded-full bg-surface pl-1.5",
        hasGone && "border-dashed border-undecided"
      )}
    >
      <AttachmentMedia className="mx-1 aspect-auto w-auto! overflow-visible bg-transparent">
        <ChipIcon chosen={chosen} known={known} />
      </AttachmentMedia>
      <AttachmentContent className="flex max-w-96 items-baseline gap-2">
        <AttachmentTitle
          title={title}
          className={cn(hasGone && "text-muted line-through")}
        >
          {title}
        </AttachmentTitle>
        <AttachmentDescription
          className={cn("mt-0 shrink-0", hasGone && "text-undecided")}
        >
          {shownDetail(chosen, known)}
        </AttachmentDescription>
      </AttachmentContent>
      <AttachmentActions className="pr-1">
        <ChipDetails chosen={chosen} known={known} onLeaveOut={onLeaveOut} />
        <AttachmentAction aria-label={`Take out ${title}`} onClick={onRemove}>
          <X aria-hidden />
        </AttachmentAction>
      </AttachmentActions>
    </Attachment>
  )
}

const ICONS: Partial<Record<PagePick["kind"], typeof Code>> = {
  lines: Code,
  text: TextQuote,
}

/** The verdicts of the trials that are sent, or what else it is. */
function ChipIcon({ chosen, known }: { chosen: Chosen; known: KnownTrials }) {
  const verdicts = new Set(
    keptTrials(chosen, known).flatMap(({ verdict }) => verdict ?? [])
  )
  if (verdicts.size > 0) {
    return (
      <span aria-hidden className="flex flex-wrap justify-center gap-0.5">
        {[...verdicts].map((verdict) => (
          <VerdictMark
            key={verdict}
            verdict={verdict as TrialVerdict}
            size={10}
          />
        ))}
      </span>
    )
  }
  const Icon = ICONS[chosen.pick.kind] ?? ListChecks
  return <Icon aria-hidden className="text-muted" />
}

/** Its trials, where some can be left out, and the way back to it on its page. */
function ChipDetails({
  chosen,
  known,
  onLeaveOut,
}: {
  chosen: Chosen
  known: KnownTrials
  onLeaveOut: (leftOut: string[]) => void
}) {
  const [isOpen, setOpen] = useState(false)
  const { pick, leftOut, marks } = chosen
  const canShow = marks.length > 0
  if (pick.trials.length < 2 && !canShow) return null
  const kept = keptTrials(chosen, known)
  const [first] = pick.trials
  const isOneCell = pick.trials.every(
    ({ task, config_slug }) =>
      task === first.task && config_slug === first.config_slug
  )

  return (
    <Popover open={isOpen} onOpenChange={setOpen}>
      <PopoverTrigger
        render={
          <AttachmentAction aria-label={`Details of ${pick.title}`}>
            <ChevronDown aria-hidden />
          </AttachmentAction>
        }
      />
      <PopoverContent
        side="top"
        align="start"
        className="max-h-(--available-height) max-w-(--available-width)"
      >
        <PopoverTitle className="wrap-anywhere">{pick.title}</PopoverTitle>
        {pick.trials.length > 1 && (
          <ul className="-mx-1 flex max-h-72 min-h-0 flex-col overflow-y-auto px-1 py-0.5 font-mono text-xs">
            {pick.trials.map((trial) => {
              const key = trialKey(trial)
              const isDeleted = known !== null && !known.has(key)
              const isKept = kept.includes(trial)
              return (
                <li key={key}>
                  <label
                    className={cn(
                      "flex min-h-7 cursor-pointer items-center gap-2.5",
                      !isKept && "text-muted"
                    )}
                  >
                    <Checkbox
                      checked={isKept}
                      // A pick without a trial would say nothing: the cross takes it out.
                      disabled={isDeleted || (isKept && kept.length === 1)}
                      onCheckedChange={(isChecked) =>
                        onLeaveOut(
                          isChecked
                            ? leftOut.filter((one) => one !== key)
                            : [...leftOut, key]
                        )
                      }
                    />
                    <span className={cn(isDeleted && "line-through")}>
                      {!isOneCell && `${trial.task} · ${trial.config_slug} · `}
                      {shortTrialId(trial.trial_id)}
                    </span>
                    <span className="ml-auto text-right">
                      {isDeleted
                        ? "deleted"
                        : [
                            trial.verdict && verdictWord(trial.verdict),
                            trial.reason,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                    </span>
                  </label>
                </li>
              )
            })}
          </ul>
        )}
        {canShow && (
          <Button
            variant="ghost"
            size="sm"
            className="-mx-1 -mb-1 justify-start text-muted"
            onClick={() => {
              setOpen(false)
              showOnPage(chosen)
            }}
          >
            Show it on the page
          </Button>
        )}
      </PopoverContent>
    </Popover>
  )
}
