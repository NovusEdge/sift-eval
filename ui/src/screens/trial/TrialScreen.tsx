import { ArrowLeft, ChevronLeft, ChevronRight } from "lucide-react"
import { useMemo } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Button, buttonVariants } from "@/components/ui/button"
import { pickable } from "@/composer/pickable"
import { trialKey, trialPick } from "@/composer/picks"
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

import { TrialPicker } from "./TrialPicker"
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
  const name = { task, config_slug: configSlug, trial_id: trialId }

  return (
    <ScreenFrame
      title={task}
      headingContext="Trial of"
      documentTitle={`${task} trial`}
      showFilters={false}
      titleAside={
        <span
          {...pickable(`trial:${trialKey(name)}`, () =>
            trialPick(name, "the trial on this page")
          )}
          className="font-mono text-base wrap-anywhere text-muted"
        >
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
            aria-label="Verdict"
            className="flex shrink-0 [scrollbar-width:thin] flex-col gap-5 min-[1100px]:w-[300px] min-[1100px]:overflow-y-auto min-[1100px]:border-r min-[1100px]:border-line min-[1100px]:pr-4 min-[1300px]:w-[340px]"
          >
            <TrialRail detail={data} />
          </aside>
          <div className="flex min-w-0 flex-1 [scrollbar-width:thin] flex-col gap-6 min-[1100px]:overflow-y-auto min-[1100px]:pr-2">
            {/* Previous and next pass through the skeleton, so this mounts anew for each
                trial, with its rows closed and its scroll at the top. */}
            <TrialReading detail={data} />
          </div>
        </div>
      )}
    </ScreenFrame>
  )
}

/** Previous, next and the picker, through a finding's trials or else the trial's repeats. */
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
  // Held back while the walk is pending, or the repeats would show and then be replaced.
  const current = isPending ? null : position
  const meaning =
    current &&
    (current.isWalk
      ? `trial ${current.step} of ${current.set.length} in the finding`
      : `repeat ${current.step} of ${current.set.length}`)

  // In place of this entry, so that one Back leaves the trials.
  function open({ task, config_slug, trial_id }: TrialListItem) {
    navigate(trialPath(task, config_slug, trial_id), {
      finding: findingId,
      replace: true,
    })
  }

  return (
    <div className="flex items-center gap-2 font-mono text-sm text-muted">
      <StepButton label="Previous trial" to={current?.previous} onOpen={open}>
        <ChevronLeft />
      </StepButton>
      {/* The digits alone do not say what they count. */}
      <p aria-live="polite" className="sr-only">
        {meaning}
      </p>
      {current && meaning && (
        <TrialPicker
          trials={shownTrials!}
          set={current.set}
          step={current.step}
          meaning={meaning}
          onPick={open}
        />
      )}
      <StepButton label="Next trial" to={current?.next} onOpen={open}>
        <ChevronRight />
      </StepButton>
    </div>
  )
}

/** Stays focusable at either end of the set, so stepping there does not drop the focus. */
function StepButton({
  label,
  to,
  onOpen,
  children,
}: {
  label: string
  to: TrialListItem | null | undefined
  onOpen: (trial: TrialListItem) => void
  children: React.ReactNode
}) {
  return (
    <SymbolButton
      size="small"
      label={label}
      disabled={!to}
      focusableWhenDisabled
      className="aria-disabled:opacity-50"
      onClick={() => to && onOpen(to)}
    >
      {children}
    </SymbolButton>
  )
}

const SCREEN_NAMES: Partial<Record<string, string>> = {
  overview: "Overview",
  observations: "Observations",
  failures: "Failures",
  eval: "Eval",
  "eval-table": "Eval",
  "eval-canvas": "Eval",
  "blind-spots": "Blind spots",
  agents: "Agents",
  experiments: "Experiments",
  dashboards: "Dashboards",
  settings: "Settings",
}

/** Back to the screen the trial was opened from; to Observations when none is known. */
function WayBack() {
  const from = openedFrom()
  const screen =
    from &&
    SCREEN_NAMES[
      matchRoute(screenPathIn(new URL(from, location.origin).pathname)).screen
    ]
  if (!screen) {
    return (
      <Link
        to="/observations"
        className={buttonVariants({ variant: "secondary" })}
      >
        <ArrowLeft aria-hidden />
        Observations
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
