import { type ReactNode, useMemo } from "react"

import type { TrialDetail } from "@/lib/api"
import { diffState } from "@/screens/failures/trialRecord"
import { Warning } from "@/screens/failures/Warning"

import { CappedText } from "./CappedText"
import { DiffFile } from "./DiffFile"
import { StepsTable } from "./StepsTable"
import { type FileDiff, fileDiffs, trialSteps } from "./trialSteps"

/** The steps, the diff, the output and the prompt of one trial, read top to bottom. */
export function TrialReading({ detail }: { detail: TrialDetail }) {
  const { turns } = useMemo(() => trialSteps(detail), [detail])
  const count = turns.reduce((sum, turn) => sum + turn.steps.length, 0)
  const { output, stderr } = detail
  const prompt = detail.run.task_snapshot.prompt ?? ""
  return (
    <>
      <Section title="Steps" aside={count > 0 && count}>
        {detail.trace.length === 0 ? (
          <Note>
            <Warning>not recorded</Warning>
          </Note>
        ) : (
          <StepsTable turns={turns} />
        )}
      </Section>
      <Diff detail={detail} />
      <Section title="Output">
        {output.trim() ? (
          <Box>
            <CappedText text={output} file="output.txt" />
          </Box>
        ) : (
          <Note>{stderr.trim() ? "stderr only" : "no output"}</Note>
        )}
        {stderr.trim() && (
          <>
            <h4 className="font-mono text-xs text-muted">stderr</h4>
            <Box>
              <CappedText text={stderr} file="stderr.txt" />
            </Box>
          </>
        )}
      </Section>
      <Section title="Prompt">
        {prompt ? (
          <Box>
            <CappedText text={prompt} />
          </Box>
        ) : (
          <Note>not recorded</Note>
        )}
      </Section>
    </>
  )
}

/** Past this many lines, a file's diff starts closed, so that a large diff does not freeze. */
const LINES_OPEN_AT_FIRST = 2000

function Diff({ detail }: { detail: TrialDetail }) {
  const files = useMemo(() => fileDiffs(detail.diff), [detail.diff])
  const state = diffState(detail)
  return (
    <Section
      title="Diff"
      aside={
        files.length > 0 &&
        `${files.length} file${files.length === 1 ? "" : "s"}`
      }
    >
      {state === "not taken" && <Note>no diff was taken</Note>}
      {(state === "truncated" || state === "not captured") && (
        <Note>
          <Warning>{state}</Warning>
        </Note>
      )}
      {state === "complete" && files.length === 0 && <Note>no changes</Note>}
      {files.map((file, index) => (
        <DiffFile
          key={file.path}
          file={file}
          isInitiallyOpen={linesUpTo(files, index) <= LINES_OPEN_AT_FIRST}
        />
      ))}
    </Section>
  )
}

/** The lines of the files up to and with this one; the first file is always within. */
const linesUpTo = (files: FileDiff[], index: number) =>
  index === 0
    ? 0
    : files
        .slice(0, index + 1)
        .reduce((sum, file) => sum + file.lines.length, 0)

function Section({
  title,
  aside,
  children,
}: {
  title: string
  aside?: ReactNode
  children: ReactNode
}) {
  return (
    <section aria-label={title} className="flex min-w-0 flex-col gap-3">
      <h2 className="flex items-baseline gap-3 border-b border-line pb-2 text-lg font-medium">
        {title}
        {aside && <span className="font-mono text-sm text-muted">{aside}</span>}
      </h2>
      {children}
    </section>
  )
}

const Note = ({ children }: { children: ReactNode }) => (
  <p className="font-mono text-muted">{children}</p>
)

const Box = ({ children }: { children: ReactNode }) => (
  <div className="rounded-lg border border-line px-3 py-2 text-xs leading-5">
    {children}
  </div>
)
