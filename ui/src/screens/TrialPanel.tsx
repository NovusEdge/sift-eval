import { Dialog } from "@base-ui/react/dialog"
import { ChevronLeft, ChevronRight, X } from "lucide-react"
import { motion, useIsPresent, useReducedMotion } from "motion/react"
import { useLayoutEffect, useMemo, useRef, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { fetchTrial, type TrialListItem } from "@/lib/api"
import { navigate, trialPath } from "@/lib/route"
import { useApi } from "@/lib/useApi"
import { ScreenBody } from "@/shell/ScreenFrame"

import { markOf } from "./failures/markOf"
import { trialPosition } from "./failures/trialPosition"
import { TrialReport } from "./failures/TrialReport"
import { useFindingWalk } from "./failures/useFindingWalk"
import { useShownTrials } from "./failures/useShownTrials"

export function TrialPanel({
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
  const { data: shownTrials } = useShownTrials()
  const { walk, isPending: isWalkPending } = useFindingWalk(
    findingId,
    shownTrials
  )
  const position = useMemo(
    () => shownTrials && trialPosition(shownTrials, trialId, walk),
    [shownTrials, trialId, walk]
  )
  // Held back while the walk is pending, or a repeat would show and then be replaced.
  const counter =
    !position || isWalkPending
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
  const panelRef = useRef<HTMLDivElement>(null)
  // Read on the first render, while the focus is still on what opened the panel.
  const [opener] = useState(() => document.activeElement as HTMLElement | null)
  const [openerFinding] = useState(() => opener?.closest("[data-finding-id]"))

  /** The mark of the trial shown last, in the finding the panel was opened from if any. */
  function whereFocusReturns() {
    // A refetch can remove the finding while the panel is open.
    if (openerFinding?.isConnected) {
      return markOf(trialId, openerFinding) ?? opener
    }
    // A cell of the table, unless the screen under the panel has changed since.
    if (opener && opener !== document.body && opener.isConnected) return opener
    return markOf(trialId)
  }
  const isPresent = useIsPresent()
  const prefersReducedMotion = useReducedMotion()
  const transition = {
    duration: prefersReducedMotion ? 0 : 0.25,
    ease: "easeOut",
  } as const

  useLayoutEffect(() => {
    panelRef.current?.scrollTo(0, 0)
  }, [trialId])

  return (
    // The route decides. Once it leaves the trial, AnimatePresence keeps the panel mounted for
    // its slide out, and by then the dialog must be closed or it would still trap the focus.
    <Dialog.Root
      open={isPresent}
      onOpenChange={(open) => {
        if (!open) navigate("/failures")
      }}
    >
      <Dialog.Portal keepMounted>
        <Dialog.Backdrop
          className="fixed inset-0 z-40 bg-scrim"
          render={
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={transition}
            />
          }
        />
        <Dialog.Popup
          ref={panelRef}
          // The panel itself, so that arrow keys scroll it and a reader starts at its name.
          initialFocus={panelRef}
          finalFocus={whereFocusReturns}
          className="fixed inset-y-0 right-0 z-40 flex w-[560px] max-w-full [scrollbar-width:thin] flex-col overflow-y-auto border-l border-line bg-surface px-8 pb-10 text-text outline-none"
          render={
            <motion.div
              initial={{ x: "100%" }}
              animate={{ x: 0 }}
              exit={{ x: "100%" }}
              transition={transition}
            />
          }
        >
          <header className="sticky top-0 z-10 -mx-8 flex items-center gap-4 bg-surface px-8 pt-7 pb-6">
            <Dialog.Title
              title={task}
              className="min-w-0 flex-1 truncate font-mono text-base"
            >
              <span className="sr-only">Trial of </span>
              {task}
              <span className="sr-only">
                , {configSlug}
                {position &&
                  `, repeat ${position.repeat} of ${position.repeats}`}
              </span>
            </Dialog.Title>
            <div className="flex min-w-0 items-center gap-2 font-mono text-sm text-muted">
              <StepButton
                label="Previous trial"
                to={isWalkPending ? null : position?.previous}
                finding={findingId}
              >
                <ChevronLeft />
              </StepButton>
              <p aria-live="polite" className="flex min-w-0 whitespace-pre">
                <span title={configSlug} className="truncate">
                  {configSlug}
                </span>
                {counter && (
                  <span title={counter.meaning}>
                    <span aria-hidden>
                      {" · "}
                      <span className="text-text">{counter.at}</span>
                      {` / ${counter.of}`}
                    </span>
                    {/* The digits alone do not say what they count, and `title` is not read. */}
                    <span className="sr-only">{`, ${counter.meaning}`}</span>
                  </span>
                )}
              </p>
              <StepButton
                label="Next trial"
                to={isWalkPending ? null : position?.next}
                finding={findingId}
              >
                <ChevronRight />
              </StepButton>
            </div>
            <Dialog.Close
              render={<SymbolButton label="Close" children={<X />} />}
            />
          </header>
          <ScreenBody
            loading={loading && <ReportSkeleton />}
            error={error}
            data={data}
          >
            {/* The key closes the folds again on the way to another trial. */}
            {data && <TrialReport key={trialId} detail={data} />}
          </ScreenBody>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

/** Stays focusable at either end of the grid, so stepping there does not drop the focus. */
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
      onClick={() =>
        to &&
        navigate(trialPath(to.task, to.config_slug, to.trial_id), { finding })
      }
    >
      {children}
    </SymbolButton>
  )
}

function ReportSkeleton() {
  return (
    <div className="flex flex-col gap-6">
      <Skeleton shape="block" height={32} width="50%" />
      <Skeleton shape="block" height={104} />
      <Skeleton shape="block" height={76} width="70%" />
      <Skeleton shape="block" height={280} />
    </div>
  )
}
