import { ArrowLeft, ChevronLeft, ChevronRight } from "lucide-react"
import { useLayoutEffect, useMemo, useRef } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Button, buttonVariants } from "@/components/ui/button"
import { ApiError, fetchTrial, type TrialListItem } from "@/lib/api"
import {
  Link,
  matchRoute,
  navigate,
  openedFrom,
  screenPathIn,
  trialPath,
} from "@/lib/route"
import { useApi } from "@/lib/useApi"
import { trialPosition } from "@/screens/failures/trialPosition"
import { useFindingWalk } from "@/screens/failures/useFindingWalk"
import { useShownTrials } from "@/screens/failures/useShownTrials"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { TrialRail } from "./TrialRail"
import { TrialReading } from "./TrialReading"

/** One trial on a screen of its own. */
export function TrialScreen({
  task,
  configSlug,
  trialId,
  findingId,
}: {
  task: string
  configSlug: string
  trialId: string
  /** The finding whose trials previous and next walk. */
  findingId: string | undefined
}) {
  const { data, loading, error } = useApi(
    () => fetchTrial(task, configSlug, trialId),
    [task, configSlug, trialId],
    { refetchOnFocus: true }
  )
  const isMissing =
    !data && error instanceof ApiError && error.code === "trial_not_found"

  const column = useRef<HTMLDivElement>(null)
  const rail = useRef<HTMLElement>(null)
  // The screen stays mounted through previous and next, and the next trial starts at its top.
  const shownTrial = useRef(trialId)
  useLayoutEffect(() => {
    if (shownTrial.current === trialId) return
    shownTrial.current = trialId
    for (const box of [column.current, rail.current]) {
      box?.scrollTo(0, 0)
      box?.closest("[data-screen-scroll]")?.scrollTo(0, 0)
    }
  }, [trialId])

  return (
    <ScreenFrame
      title={task}
      headingContext="Trial of"
      documentTitle={`${task} trial`}
      showFilters={false}
      titleAside={
        <span className="font-mono text-base wrap-anywhere text-muted">
          {configSlug}
        </span>
      }
      actions={
        <>
          <Walk trialId={trialId} findingId={findingId} />
          <WayBack />
        </>
      }
      loading={loading && <TrialSkeleton />}
      error={isMissing ? null : error}
      data={data}
    >
      {isMissing && (
        <div className="m-auto flex flex-col items-center gap-3">
          <p className="text-muted">Trial not found</p>
          <p className="font-mono text-sm wrap-anywhere text-muted">
            {trialId}
          </p>
          <WayBack />
        </div>
      )}
      {data && (
        <div className="flex shrink-0 flex-col gap-8 text-sm min-[1100px]:min-h-0 min-[1100px]:flex-1 min-[1100px]:shrink min-[1100px]:flex-row">
          <aside
            ref={rail}
            aria-label="Verdict"
            className="flex shrink-0 [scrollbar-width:thin] flex-col gap-5 min-[1100px]:w-[300px] min-[1100px]:overflow-y-auto min-[1100px]:border-r min-[1100px]:border-line min-[1100px]:pr-4 min-[1300px]:w-[340px]"
          >
            <TrialRail detail={data} />
          </aside>
          <div
            ref={column}
            className="flex min-w-0 flex-1 [scrollbar-width:thin] flex-col gap-6 min-[1100px]:overflow-y-auto min-[1100px]:pr-2"
          >
            {/* The key closes the rows again on the way to another trial. */}
            <TrialReading key={data.run.trial_id} detail={data} />
          </div>
        </div>
      )}
    </ScreenFrame>
  )
}

/** Previous and next through a finding's trials, else through the trials the filters show. */
function Walk({
  trialId,
  findingId,
}: {
  trialId: string
  findingId: string | undefined
}) {
  const { data: shownTrials } = useShownTrials()
  const { walk, isPending } = useFindingWalk(findingId, shownTrials)
  const position = useMemo(
    () => shownTrials && trialPosition(shownTrials, trialId, walk),
    [shownTrials, trialId, walk]
  )
  // Held back while the walk is pending, or a repeat would show and then be replaced.
  const counter =
    !position || isPending
      ? null
      : position.inWalk
        ? {
            at: position.inWalk.step,
            of: position.inWalk.steps,
            meaning: `trial ${position.inWalk.step} of ${position.inWalk.steps} in the finding`,
          }
        : {
            at: position.repeat,
            of: position.repeats,
            meaning: `repeat ${position.repeat} of ${position.repeats}`,
          }
  return (
    <div className="flex items-center gap-2 font-mono text-sm text-muted">
      <StepButton
        label="Previous trial"
        to={isPending ? null : position?.previous}
        finding={findingId}
      >
        <ChevronLeft />
      </StepButton>
      <p aria-live="polite">
        {counter && (
          <span title={counter.meaning}>
            <span aria-hidden>
              <span className="text-text">{counter.at}</span>
              {` / ${counter.of}`}
            </span>
            {/* The digits alone do not say what they count, and `title` is not read. */}
            <span className="sr-only">{counter.meaning}</span>
          </span>
        )}
      </p>
      <StepButton
        label="Next trial"
        to={isPending ? null : position?.next}
        finding={findingId}
      >
        <ChevronRight />
      </StepButton>
    </div>
  )
}

/** Stays focusable at either end of the walk, so stepping there does not drop the focus. */
function StepButton({
  label,
  to,
  finding,
  children,
}: {
  label: string
  to: TrialListItem | null | undefined
  finding: string | undefined
  children: React.ReactNode
}) {
  return (
    <SymbolButton
      size="small"
      label={label}
      disabled={!to}
      focusableWhenDisabled
      className="aria-disabled:opacity-50"
      // In place of this entry, so that one Back leaves the trials.
      onClick={() =>
        to &&
        navigate(trialPath(to.task, to.config_slug, to.trial_id), {
          finding,
          replace: true,
        })
      }
    >
      {children}
    </SymbolButton>
  )
}

const SCREEN_NAMES: Partial<Record<string, string>> = {
  overview: "Overview",
  failures: "Failures",
  eval: "Eval",
  "blind-spots": "Blind spots",
  agents: "Agents",
  experiments: "Experiments",
  dashboards: "Dashboards",
  settings: "Settings",
}

/** Back to the screen the trial was opened from; to Failures when none is known. */
function WayBack() {
  const from = openedFrom()
  const screen =
    from &&
    SCREEN_NAMES[
      matchRoute(screenPathIn(new URL(from, location.origin).pathname)).screen
    ]
  if (!screen) {
    return (
      <Link to="/failures" className={buttonVariants({ variant: "secondary" })}>
        <ArrowLeft aria-hidden />
        Failures
      </Link>
    )
  }
  return (
    <Button variant="secondary" onClick={() => history.back()}>
      <ArrowLeft aria-hidden />
      {screen}
    </Button>
  )
}

function TrialSkeleton() {
  return (
    <div className="flex flex-col gap-8 min-[1100px]:flex-row">
      <div className="flex flex-col gap-5 min-[1100px]:w-[300px] min-[1300px]:w-[340px]">
        <Skeleton shape="block" height={32} width="50%" />
        <Skeleton shape="block" height={104} />
        <Skeleton shape="block" height={180} />
        <Skeleton shape="block" height={160} />
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <Skeleton shape="block" height={36} />
        <Skeleton shape="block" height={420} />
      </div>
    </div>
  )
}
