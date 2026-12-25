import { DiffFile } from "./DiffFile"
import type { FileDiff } from "./trialSteps"

/** Past this many lines, a file's diff starts closed, so that a large diff does not freeze. */
const LINES_OPEN_AT_FIRST = 2000

export function DiffFiles({ files }: { files: FileDiff[] }) {
  return files.map((file, index) => (
    <DiffFile
      key={file.path}
      file={file}
      isInitiallyOpen={linesUpTo(files, index) <= LINES_OPEN_AT_FIRST}
    />
  ))
}

/** The lines of the files up to and with this one; the first file is always within. */
const linesUpTo = (files: FileDiff[], index: number) =>
  index === 0
    ? 0
    : files
        .slice(0, index + 1)
        .reduce((sum, file) => sum + file.lines.length, 0)
