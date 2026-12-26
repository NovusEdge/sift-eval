import { Gavel, LoaderCircle, Play } from "lucide-react"
import { useEffect, useEffectEvent, useState } from "react"

import { HoverText } from "@/components/sift/HoverText"
import { formatDayTime } from "@/components/sift/format"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Tag } from "@/components/sift/Tag"
import { Tile } from "@/components/sift/Tile"
import { Button } from "@/components/ui/button"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover"
import {
  fetchRounds,
  type Round,
  type RoundList,
  type RoundsAsk,
  type RoundTrial,
  startRounds,
} from "@/lib/api"
import { useLiveApi } from "@/lib/live"
import { Link, proposalPath, trialPath } from "@/lib/route"
import { cn } from "@/lib/utils"
import { useOverviewBatch } from "@/shell/useOverviewBatch"

import { flips, knownAnswers } from "./rounds"

const AT_FIRST = 5

/** What each change to the grader did to the verdicts of one batch's trials. */
export function RoundsCard({ grader }: { grader: string | undefined }) {
  const { batch } = useOverviewBatch()
  const { data, error, refetch } = useLiveApi(
    async () => (grader ? fetchRounds({ grader, batch }) : null),
    [grader, batch],
    "proposals"
  )
  const [askError, setAskError] = useState<Error | null>(null)
  const [isAsking, setIsAsking] = useState(false)
  useAskAgainWhileGrading(data, error, refetch)

  async function ask(wanted: Pick<RoundsAsk, "round" | "judge">) {
    setIsAsking(true)
    setAskError(null)
    try {
      const reply = await startRounds({ grader, batch, ...wanted })
      refetch(() => reply)
    } catch (failure) {
      setAskError(failure as Error)
    }
    setIsAsking(false)
  }

  return (
    <RoundsView
      list={data}
      error={askError ?? error}
      isAsking={isAsking}
      onAsk={ask}
    />
  )
}

/** Grading writes no event, so the card asks every 2 seconds while it runs. */
function useAskAgainWhileGrading(
  list: RoundList | null,
  error: Error | null,
  refetch: () => void
) {
  const askAgain = useEffectEvent(() => {
    if (!document.hidden) refetch()
  })
  // Each answer or failure starts the next wait, so requests never pile up.
  useEffect(() => {
    if (!list?.running) return
    const timer = setTimeout(askAgain, 2000)
    return () => clearTimeout(timer)
  }, [list, error])
}

export function RoundsView({
  list,
  error,
  isAsking,
  onAsk,
}: {
  /** Null while it loads or after it failed. */
  list: RoundList | null
  error: Error | null
  isAsking: boolean
  onAsk: (wanted: Pick<RoundsAsk, "round" | "judge">) => void
}) {
  const [showsAll, setShowsAll] = useState(false)
  const rounds = list?.rounds ?? []
  const shown = showsAll ? rounds : rounds.slice(0, AT_FIRST)
  const isGrading = !!list?.running
  const failure = error?.message ?? list?.error

  return (
    // `shrink-0`: the screen is a flex column that scrolls.
    <Tile
      title="Rounds"
      className="shrink-0"
      actions={
        isGrading && (
          <p role="status" className="flex items-center gap-2 text-muted">
            <LoaderCircle aria-hidden className="size-4 animate-spin" />
            Grading saved trials
          </p>
        )
      }
    >
      {failure && (
        <p role="alert" className="mb-3 wrap-anywhere text-fail">
          {failure}
        </p>
      )}
      {list && rounds.length === 0 && (
        <p className="text-muted">
          A round appears here after the eval changes.
        </p>
      )}
      {!list && !failure && <p className="text-muted">Loading</p>}
      {rounds.length > 0 && (
        <ul className="@container border-t border-line">
          {shown.map((round, at) => (
            <RoundRow
              key={round.number}
              round={round}
              // The list has every round, so the last one shown still has its neighbour.
              older={rounds[at + 1]}
              batch={list!.batch_id}
              isBusy={isAsking || isGrading}
              onAsk={onAsk}
            />
          ))}
        </ul>
      )}
      {rounds.length > shown.length && (
        <Button
          variant="outline"
          size="sm"
          className="mt-4"
          onClick={() => setShowsAll(true)}
        >
          Show older
        </Button>
      )}
    </Tile>
  )
}

function RoundRow({
  round,
  older,
  batch,
  isBusy,
  onAsk,
}: {
  round: Round
  older: Round | undefined
  batch: string | null
  isBusy: boolean
  onAsk: (wanted: Pick<RoundsAsk, "round" | "judge">) => void
}) {
  const ungraded = round.trials.filter((trial) => !trial.verdict).length
  const known = knownAnswers(round.known_runs)
  const moved = older && flips(round, older)
  const unasked = round.judge_calls
  const asks = round.judges
    .map(({ check, provider, model }) =>
      `${check} (${provider} ${model})`.replace("( ", "(")
    )
    .join(", ")
  return (
    <li className="grid grid-cols-[8.5rem_minmax(0,1fr)] items-center gap-x-4 gap-y-2 border-b border-line py-3 @2xl:grid-cols-[8.5rem_minmax(0,1fr)_minmax(0,1fr)]">
      <time dateTime={round.made_at} className="font-mono text-xs text-muted">
        {formatDayTime(round.made_at)}
      </time>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <span className="min-w-0 wrap-anywhere">
          {round.proposal_id ? (
            <Link
              to={proposalPath(round.proposal_id)}
              className="text-accent underline"
            >
              {round.why}
            </Link>
          ) : (
            round.why
          )}
        </span>
        {round.rebuilt && (
          <Tag title="Rebuilt from a proposal: its scripts and hidden tests are today's">
            rebuilt
          </Tag>
        )}
        {round.approximate && (
          <Tag title={round.approximate_why.join("; ")}>approximate</Tag>
        )}
      </div>
      <div className="col-start-2 flex flex-wrap items-center gap-3 font-mono text-xs @2xl:col-start-3 @2xl:justify-end">
        {round.trials.length === 0 && (
          <span className="text-muted">No trials</span>
        )}
        {moved && (
          <>
            <FlipCount
              label="pass to fail"
              trials={moved.toFail}
              batch={batch}
              color="text-fail"
            />
            <FlipCount
              label="fail to pass"
              trials={moved.toPass}
              batch={batch}
              color="text-pass"
            />
            {moved.isPartial && <span className="text-muted">partial</span>}
          </>
        )}
        <KnownCount {...known} />
        {(ungraded > 0 || known.ungraded > 0) && (
          <>
            <span className="text-muted">
              {ungraded === 0
                ? `${known.ungraded} known ${known.ungraded === 1 ? "run" : "runs"} not graded`
                : ungraded === round.trials.length
                  ? "Not graded"
                  : `${ungraded} not graded`}
            </span>
            <IconAction
              label="Grade this round"
              disabled={isBusy}
              onClick={() => onAsk({ round: round.number })}
            >
              <Play />
            </IconAction>
          </>
        )}
        {unasked > 0 && (
          <>
            <span className="text-undecided">
              {unasked} judge {unasked === 1 ? "check" : "checks"} not asked
            </span>
            <IconAction
              label={`Ask ${asks}: ${unasked} model ${unasked === 1 ? "call" : "calls"}`}
              disabled={isBusy}
              onClick={() => onAsk({ round: round.number, judge: true })}
            >
              <Gavel />
            </IconAction>
          </>
        )}
      </div>
    </li>
  )
}

function IconAction({
  label,
  disabled,
  onClick,
  children,
}: {
  label: string
  disabled: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <HoverText label={label}>
      <SymbolButton
        size="small"
        label={label}
        disabled={disabled}
        onClick={onClick}
      >
        {children}
      </SymbolButton>
    </HoverText>
  )
}

/** How many known runs this version answers right, which opens the ones it gets wrong. */
function KnownCount({
  answered,
  wrong,
  waiting,
}: ReturnType<typeof knownAnswers>) {
  const count = `Known runs ${answered - wrong.length}/${answered}`
  return (
    <>
      {wrong.length > 0 ? (
        <Popover>
          <PopoverTrigger className="cursor-pointer rounded-sm text-fail underline underline-offset-4 outline-ring focus-visible:outline-2">
            {count}
          </PopoverTrigger>
          <PopoverContent align="end" className="max-h-80 overflow-y-auto">
            <ul className="flex flex-col gap-2 font-mono text-xs">
              {wrong.map((run) => (
                <li key={`${run.task}/${run.name}`} className="wrap-anywhere">
                  {run.task} / {run.name}
                  {run.wrong!.map((line) => (
                    <p key={line} className="text-muted">
                      {line}
                    </p>
                  ))}
                </li>
              ))}
            </ul>
          </PopoverContent>
        </Popover>
      ) : (
        answered > 0 && <span className="text-muted">{count}</span>
      )}
      {waiting > 0 && (
        <span className="text-muted">
          {waiting} known {waiting === 1 ? "run" : "runs"} not known yet
        </span>
      )}
    </>
  )
}

/** A count of verdicts that changed, which opens the trials behind it. */
function FlipCount({
  label,
  trials,
  batch,
  color,
}: {
  label: string
  trials: RoundTrial[]
  batch: string | null
  color: string
}) {
  const text = `${trials.length} ${label}`
  if (trials.length === 0) return <span className="text-muted">{text}</span>
  return (
    <Popover>
      <PopoverTrigger
        className={cn(
          "cursor-pointer rounded-sm underline underline-offset-4 outline-ring focus-visible:outline-2",
          color
        )}
      >
        {text}
      </PopoverTrigger>
      <PopoverContent align="end" className="max-h-80 overflow-y-auto">
        <ul className="flex flex-col gap-2 font-mono text-xs">
          {trials.map(({ task, config_slug, trial_id }) => (
            <li key={`${task}/${config_slug}/${trial_id}`}>
              <Link
                to={trialPath(task, config_slug, trial_id)}
                // The batch goes along, or the trial's previous and next walk every batch.
                filters={batch ? { batch } : {}}
                className="block wrap-anywhere text-accent underline"
              >
                {task}, {config_slug}, {trial_id}
              </Link>
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  )
}
