import { useMemo } from "react"

import { type DiffLine, diffLines } from "./diffLines"
import { DiffLineList } from "./DiffLineList"
import { Fold } from "./Fold"
import type { DiffState } from "./trialRecord"
import { Warning } from "./Warning"

export function DiffFold({ diff, state }: { diff: string; state: DiffState }) {
  const lines = useMemo(() => (diff ? diffLines(diff) : []), [diff])
  return (
    <Fold title="Diff" summary={<DiffSummary lines={lines} state={state} />}>
      {diff ? <DiffLineList lines={lines} label="Diff" /> : null}
    </Fold>
  )
}

function DiffSummary({
  lines,
  state,
}: {
  lines: DiffLine[]
  state: DiffState
}) {
  if (state === "not taken") return "no diff was taken"
  if (state !== "complete") return <Warning>{state}</Warning>
  if (lines.length === 0) return "no changes"
  const files = lines.filter((line) => line.kind === "file").length
  return files === 1 ? "1 file" : `${files} files`
}
