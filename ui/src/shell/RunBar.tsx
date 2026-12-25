import { Tooltip } from "@base-ui/react/tooltip"
import { ChevronDown, X } from "lucide-react"
import { type ReactNode, useMemo } from "react"

import { DitherGradient } from "@/components/dither-kit/gradient"
import { Moon, type MoonState } from "@/components/fabricui/moon"
import { formatDayTime } from "@/components/sift/format"
import { Button } from "@/components/ui/button"
import type { BatchProgress } from "@/lib/api"
import {
  addDismissed,
  finishedText,
  foldRunBars,
  lastHeard,
  parseDismissed,
  progressLabel,
  runBars,
  runName,
  spanSince,
  stoppedText,
  timeLeft,
  trackShares,
} from "@/lib/data/runProgress"
import { useFilters } from "@/lib/filters"
import {
  announceStoredText,
  textStore,
  useSettings,
  useStoredText,
} from "@/lib/settings"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"

import { useRuns } from "./runs"

const MOST_TRIALS_LISTED = 6

const dismissedStore = textStore("sift.dismissedRuns", () => localStorage)

/** Kept, so that the bars a person opened are still open on the next screen. */
const openStore = textStore("sift.runBarsOpen", () => localStorage)

function dismiss(batchId: string) {
  dismissedStore.write(addDismissed(dismissedStore.read(), batchId))
  announceStoredText()
}

/** A row for each batch of the open eval that runs, or stopped or finished a short while ago. */
export function RunBars() {
  const { batches, justFinished } = useRuns()
  const dismissedText = useStoredText(dismissedStore)
  const dismissed = useMemo(
    () => parseDismissed(dismissedText),
    [dismissedText]
  )
  // A day's limit does not need the second that the elapsed times tick by.
  const now = useNow()
  const bars = runBars(batches, { now, dismissed, justFinished })
  const { lead, others, othersCount, othersText } = foldRunBars(bars)
  const isOpen = useStoredText(openStore) === "open"
  if (!lead) return null
  return (
    <div className="flex flex-col gap-2">
      <RunBar
        batch={lead}
        end={
          othersCount > 0 && (
            <Button
              variant="secondary"
              size="xs"
              aria-expanded={isOpen}
              title={isOpen ? "Show only this batch" : `Also: ${othersText}`}
              aria-label={
                isOpen
                  ? "Show only this batch"
                  : `Show ${othersCount} more: ${othersText}`
              }
              onClick={() => {
                openStore.write(isOpen ? "" : "open")
                announceStoredText()
              }}
              className="font-mono"
            >
              +{othersCount}
              <ChevronDown
                aria-hidden
                className={cn("transition-transform", isOpen && "rotate-180")}
              />
            </Button>
          )
        }
      />
      {isOpen &&
        others.map((batch) => <RunBar key={batch.batch_id} batch={batch} />)}
      {isOpen && bars.moreRunning > 0 && (
        <p className="text-xs text-muted">{bars.moreRunning} more running</p>
      )}
    </div>
  )
}

const MOON: Record<
  BatchProgress["state"],
  { state: MoonState; label: string }
> = {
  // Not "thinking": its shadow covers the whole face for part of each cycle, and at this
  // size the mark is then gone.
  running: { state: "searching", label: "Running" },
  stopped: { state: "idle", label: "Stopped" },
  finished: { state: "done", label: "Finished" },
}

export function BatchMoon({ state }: { state: BatchProgress["state"] }) {
  const { settings } = useSettings()
  return (
    <span className="flex shrink-0">
      {/* It caches its colours, so a change of mode needs a new one. */}
      <Moon
        key={settings.mode}
        size={20}
        state={MOON[state].state}
        paused={state !== "running"}
        label={MOON[state].label}
      />
    </span>
  )
}

function RunBar({
  batch,
  end,
}: {
  batch: BatchProgress
  /** A control after the figures. */
  end?: ReactNode
}) {
  const { setFilters } = useFilters()
  const name = runName(batch)
  const { state, batch_id } = batch
  return (
    <div className="@container">
      <div className="flex items-center gap-3 rounded-xl border border-line px-3 py-1.5 font-mono text-xs">
        <BatchMoon state={state} />
        <button
          type="button"
          title={name}
          onClick={() => setFilters({ batch: batch_id })}
          className="max-w-64 min-w-16 cursor-pointer truncate rounded-sm text-left text-sm outline-ring hover:text-accent focus-visible:outline-2"
        >
          {name}
        </button>
        <Track batch={batch} />
        {state === "running" && <RunningFigures batch={batch} />}
        {state === "stopped" && <StoppedFigures batch={batch} />}
        {state === "finished" && (
          <span className="shrink-0">{finishedText(batch)}</span>
        )}
        {end}
      </div>
    </div>
  )
}

/** The elapsed time is drawn apart from the bar, so that the tick redraws only the figures. */
function RunningFigures({ batch }: { batch: BatchProgress }) {
  const now = useNow(1000)
  const left = timeLeft(batch, now)
  return (
    <>
      <span className="shrink-0">
        {batch.finished} / {batch.planned}
      </span>
      <span className="shrink-0 text-muted @max-md:hidden">
        {spanSince(batch.started_at, now)}
      </span>
      {left && (
        <span className="shrink-0 text-muted @max-2xl:hidden">{left}</span>
      )}
    </>
  )
}

function StoppedFigures({ batch }: { batch: BatchProgress }) {
  const now = useNow()
  return (
    <>
      <span className="shrink-0">{stoppedText(batch)}</span>
      <span
        title={formatDayTime(batch.heartbeat_at)}
        className="shrink-0 text-muted @max-xl:hidden"
      >
        {lastHeard(batch, now)}
      </span>
      <Button
        variant="secondary"
        size="icon-xs"
        title="Dismiss"
        aria-label={`Dismiss the stopped batch ${runName(batch)}`}
        onClick={() => dismiss(batch.batch_id)}
      >
        <X aria-hidden />
      </Button>
    </>
  )
}

/** Finished in a solid fill, in flight dithered after it, the rest empty. */
function Track({ batch }: { batch: BatchProgress }) {
  const shares = trackShares(batch)
  const waiting = batch.planned - batch.started
  const inFlight = batch.started - batch.finished
  return (
    <Tooltip.Root>
      <Tooltip.Trigger
        render={<div />}
        role="progressbar"
        tabIndex={0}
        aria-label={progressLabel(batch)}
        aria-valuemin={0}
        aria-valuemax={batch.planned}
        aria-valuenow={batch.finished}
        aria-valuetext={
          batch.state === "running"
            ? `${batch.finished} finished, ${inFlight} in flight, ${waiting} waiting`
            : `${batch.finished} of ${batch.planned} finished`
        }
        // Taller than the bar it holds, to be easy to point at.
        className="flex h-5 min-w-20 flex-1 items-center rounded-sm outline-ring focus-visible:outline-2"
      >
        <span className="flex h-2 w-full overflow-hidden rounded-sm bg-line">
          <span
            className={
              batch.state === "stopped" ? "bg-(--color-muted)" : "bg-primary"
            }
            style={{ width: `${shares.finished}%` }}
          />
          {shares.inFlight > 0 && (
            <span
              // Wide enough for the dither to fade: a few trials of many are a narrower share.
              className="relative min-w-8"
              style={{ width: `${shares.inFlight}%` }}
            >
              <DitherGradient from="accent" direction="right" cell={2} />
            </span>
          )}
        </span>
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Positioner side="bottom" sideOffset={4} className="z-50">
          <Tooltip.Popup className="max-w-sm rounded-md border border-line bg-raised px-2 py-1 font-mono text-xs text-text">
            <Counts batch={batch} />
          </Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  )
}

function Counts({ batch }: { batch: BatchProgress }) {
  const now = useNow(1000)
  const listed = batch.in_flight.slice(0, MOST_TRIALS_LISTED)
  const unlisted = batch.in_flight.length - listed.length
  const isRunning = batch.state === "running"
  return (
    <>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3">
        <dt className="text-muted">Finished</dt>
        <dd>{batch.finished}</dd>
        {isRunning && (
          <>
            <dt className="text-muted">In flight</dt>
            <dd>{batch.started - batch.finished}</dd>
            <dt className="text-muted">Waiting</dt>
            <dd>{batch.planned - batch.started}</dd>
          </>
        )}
        {!isRunning && (
          <>
            <dt className="text-muted">Not finished</dt>
            <dd>{batch.planned - batch.finished}</dd>
          </>
        )}
        <dt className="text-muted">Jobs</dt>
        <dd>{batch.jobs}</dd>
      </dl>
      {isRunning && listed.length > 0 && (
        <ul className="mt-2 border-t border-line pt-1">
          {listed.map((trial) => (
            <li key={trial.trial_id} className="flex justify-between gap-3">
              <span className="min-w-0 wrap-anywhere">
                {trial.task} <span className="text-muted">{trial.config}</span>
              </span>
              <span className="shrink-0">
                {spanSince(trial.started_at, now)}
              </span>
            </li>
          ))}
          {unlisted > 0 && <li className="text-muted">+{unlisted} more</li>}
        </ul>
      )}
    </>
  )
}
