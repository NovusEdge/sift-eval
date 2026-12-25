import { CircleAlert } from "lucide-react"
import { Fragment } from "react"

import { pickable } from "@/composer/pickable"
import { trialKey, trialPick } from "@/composer/picks"
import type { ProposalExample, ProposalRevision } from "@/lib/api"
import { cn } from "@/lib/utils"

import { type Answer, isSameTrial, pickSentences, triedChecks } from "./answers"
import { counted, signsTitle, verdictWord } from "./outcomes"
import { Section, TrialLink, Verdict } from "./parts"

export function CheckAnswers({ revision }: { revision: ProposalRevision }) {
  const { evidence, examples, look_at, preview } = revision
  const tried = triedChecks(evidence).map(({ check }) => check)
  const notRun = Object.entries(evidence.not_run).filter(
    ([check]) => !tried.includes(check)
  )
  const hasNothing =
    examples.length === 0 &&
    evidence.answers.length === 0 &&
    evidence.per_task.length === 0 &&
    evidence.picks.length === 0 &&
    evidence.not_reached === 0 &&
    notRun.length === 0 &&
    look_at.length === 0
  if (hasNothing) return null

  return (
    <Section title="How the check answers">
      <div className="flex flex-col gap-4">
        {evidence.per_task.length > 0 && preview.stale > 0 && (
          <p className="leading-relaxed text-muted">
            It also ran on the trials with older grades, so it can count more
            passes than the table above.
          </p>
        )}
        {notRun.map(([check, reason]) => (
          <p key={check} className="wrap-anywhere text-muted">
            {check} was not run when it was proposed: {reason}.
          </p>
        ))}
        {look_at.length > 0 && <Signs lines={look_at} />}
        {examples.length > 0 && (
          <Examples examples={examples} answers={evidence.answers} />
        )}
        <Picks revision={revision} />
        <CountsPerTask counts={evidence.per_task} />
        {evidence.not_reached > 0 && (
          <p className="text-muted">
            {counted(evidence.not_reached, "trial")}{" "}
            {evidence.not_reached === 1 ? "was" : "were"} not reached in time
            and {evidence.not_reached === 1 ? "is" : "are"} not in the counts.
          </p>
        )}
      </div>
    </Section>
  )
}

function Signs({ lines }: { lines: string[] }) {
  return (
    <div className="rounded-xl border border-line bg-raised px-4 pt-3 pb-3.5">
      <p className="mb-2 flex items-center gap-2.5 font-medium">
        <CircleAlert aria-hidden className="size-4 shrink-0 text-undecided" />
        {signsTitle(lines.length)}
      </p>
      <ul className="flex flex-col gap-1.5 pl-6.5 leading-normal wrap-anywhere">
        {lines.map((line, index) => (
          <li key={index}>{line}</li>
        ))}
      </ul>
    </div>
  )
}

const EXAMPLE_COLUMNS =
  "grid grid-cols-[minmax(0,1fr)_4.5rem_4.5rem_4.75rem] gap-3 px-4"

function Examples({
  examples,
  answers,
}: {
  examples: ProposalExample[]
  answers: Answer[]
}) {
  const namesChecks = new Set(examples.map((example) => example.check)).size > 1
  return (
    <div role="table" className="rounded-xl border border-line">
      <div
        role="row"
        className={cn(EXAMPLE_COLUMNS, "py-2 text-xs text-muted")}
      >
        <span role="columnheader">examples from the agent</span>
        <span role="columnheader">expected</span>
        <span role="columnheader">answer</span>
        <span role="columnheader" className="sr-only">
          outcome
        </span>
      </div>
      {examples.map((example) => (
        <Example
          key={`${example.check}/${example.task}/${example.config_slug}/${example.trial_id}`}
          example={example}
          namesCheck={namesChecks}
          isCutOff={answers.some(
            (answer) =>
              answer.cut_off &&
              answer.check === example.check &&
              isSameTrial(answer, example)
          )}
        />
      ))}
    </div>
  )
}

const OUTCOME = {
  right: "right",
  wrong: "wrong",
  not_known: "not known",
}

function Example({
  example,
  namesCheck,
  isCutOff,
}: {
  example: ProposalExample
  namesCheck: boolean
  isCutOff: boolean
}) {
  const { dropped, verdict, outcome } = example
  const isWrong = !dropped && outcome === "wrong"
  // Without an answer there is nothing to judge, and the answer column says so.
  const mark = dropped ? "dropped" : verdict === null ? "" : OUTCOME[outcome]
  const answered =
    verdict === null ? "was not run" : `answers ${verdictWord(verdict)}`
  const said = `${example.check} ${answered}, ${verdictWord(example.expected)} expected`
  return (
    <div
      role="row"
      {...pickable(`example:${trialKey(example)}:${said}`, () =>
        trialPick(example, said)
      )}
      className={cn(EXAMPLE_COLUMNS, "items-center border-t border-line py-3")}
    >
      <div role="cell" className="flex min-w-0 flex-col gap-1 wrap-anywhere">
        <TrialLink trial={example} className={cn(dropped && "text-muted")} />
        {namesCheck && <span className="font-mono">{example.check}</span>}
        <span className="leading-normal text-muted">{example.why}</span>
        {example.notes && (
          <span className="text-muted">Check: {example.notes}</span>
        )}
        {isCutOff && (
          <span className="text-muted">
            The saved diff is cut off, so this answer says nothing about the
            check.
          </span>
        )}
        {Object.entries(example.reviews).map(([reviewer, review]) => (
          <span key={reviewer} className="text-muted">
            {reviewer} reviewed it as {verdictWord(review)}.
          </span>
        ))}
      </div>
      <span role="cell">
        <Verdict verdict={example.expected} />
      </span>
      <span role="cell">
        {verdict === null ? (
          <span className="font-mono text-muted">not run</span>
        ) : (
          <Verdict verdict={verdict} />
        )}
      </span>
      <span
        role="cell"
        className={cn(
          "text-right",
          isWrong ? "font-medium text-undecided" : "text-muted"
        )}
      >
        {mark}
      </span>
    </div>
  )
}

function Picks({ revision }: { revision: ProposalRevision }) {
  const { preview, evidence } = revision
  const { compared, stale, needs_skipped_check, not_reached } = preview
  // With no verdict changes to pick from, sift picks trials that pass today.
  const picksPassing =
    Boolean(preview.not_possible) ||
    compared + stale + needs_skipped_check + not_reached === 0
  const source = picksPassing
    ? "one passing trial from each task"
    : "one trial from each task whose verdicts change"
  const sentences = pickSentences(evidence)
  // A check that was not run leaves the picks without answers, and they are still worth a look.
  if (sentences.length === 0 && evidence.picks.length > 0) {
    return (
      <p className="leading-relaxed text-muted">
        sift also picked {source}:{" "}
        {evidence.picks.map((pick, index) => (
          <Fragment key={`${pick.task}/${pick.config_slug}/${pick.trial_id}`}>
            {index > 0 && ", "}
            <TrialLink
              trial={pick}
              picksAs="picked by sift"
              className="text-text"
            />
          </Fragment>
        ))}
        .
      </p>
    )
  }
  return sentences.map(({ check, picks, verdictForAll }) => (
    <p key={check} className="leading-relaxed wrap-anywhere text-muted">
      sift also picked {source},{" "}
      {verdictForAll
        ? `and ${check} answers ${verdictWord(verdictForAll)} on ${picks.length === 1 ? "it" : `all ${picks.length}`}: `
        : `where ${check} answers: `}
      {picks.map((pick, index) => (
        <Fragment key={`${pick.task}/${pick.config_slug}/${pick.trial_id}`}>
          {index > 0 && ", "}
          <TrialLink
            trial={pick}
            picksAs={`${check} answers ${verdictWord(pick.verdict)}`}
            className="text-text"
          />
          {!verdictForAll &&
            ` ${verdictWord(pick.verdict)}${pick.cut_off ? " (diff cut off)" : ""}`}
        </Fragment>
      ))}
      .
    </p>
  ))
}

function CountsPerTask({
  counts,
}: {
  counts: ProposalRevision["evidence"]["per_task"]
}) {
  if (counts.length === 0) return null
  const checks = [...new Set(counts.map((count) => count.check))]
  return (
    <details>
      <summary className="cursor-pointer rounded-sm outline-ring focus-visible:outline-2">
        Counts per task
      </summary>
      {checks.map((check) => (
        <table key={check} className="mt-3 w-full">
          <caption className="mb-1 text-left font-mono wrap-anywhere">
            {check}
          </caption>
          <thead className="text-xs text-muted">
            <tr>
              <th className="text-left font-normal">task</th>
              <th className="text-right font-normal">fails</th>
              <th className="text-right font-normal">fails of passing</th>
              <th className="text-right font-normal">no answer</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {counts
              .filter((count) => count.check === check)
              .map((count) => (
                <tr key={count.task} className="border-t border-line">
                  <th className="py-1.5 text-left font-normal wrap-anywhere">
                    {count.task}
                  </th>
                  <td className="text-right whitespace-nowrap">
                    {count.fails} of {count.trials}
                  </td>
                  <td className="text-right whitespace-nowrap">
                    {count.passing_failed} of {count.passing}
                  </td>
                  <td className="text-right">{count.no_answer}</td>
                </tr>
              ))}
          </tbody>
        </table>
      ))}
    </details>
  )
}
