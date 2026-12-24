import { Fold } from "./Fold"
import { firstPart } from "./trialText"

/** Enough to fill the header's one line, since an output can be megabytes long. */
const PREVIEW_LENGTH = 200

/** What the agent printed. A command's checks read this text, so their notes refer to it. */
export function OutputFold({
  output,
  stderr,
}: {
  output: string
  stderr: string
}) {
  const hasOutput = output.trim() !== ""
  const hasStderr = stderr.trim() !== ""
  if (!hasOutput && !hasStderr) {
    return (
      <Fold title="Output" summary="No output">
        {null}
      </Fold>
    )
  }
  return (
    <Fold
      title="Output"
      summary={
        hasOutput ? (
          <span aria-hidden className="group-data-panel-open:hidden">
            {output.trim().slice(0, PREVIEW_LENGTH)}
          </span>
        ) : (
          "stderr only"
        )
      }
    >
      {/* Focusable, so that the keyboard can scroll it. */}
      <div
        role="region"
        aria-label="Output"
        tabIndex={0}
        className="max-h-100 [scrollbar-width:thin] overflow-y-auto rounded-sm border border-line px-3 py-2 font-mono text-xs leading-5 outline-ring focus-visible:outline-2"
      >
        {hasOutput ? (
          <Text file="output.txt">{output}</Text>
        ) : (
          <p className="text-muted">No output</p>
        )}
        {hasStderr && (
          <>
            <h4 className="mt-4 mb-1 text-muted">stderr</h4>
            <Text file="stderr.txt">{stderr}</Text>
          </>
        )}
      </div>
    </Fold>
  )
}

/** The start of a file that the run folder holds in full. */
function Text({ file, children }: { file: string; children: string }) {
  const { shown, hiddenLines, hiddenCharacters } = firstPart(children)
  const hidden = [
    hiddenLines > 0 && counted(hiddenLines, "more line"),
    counted(hiddenCharacters, hiddenLines > 0 ? "character" : "more character"),
  ]
  return (
    <>
      <pre className="font-mono break-words whitespace-pre-wrap">{shown}</pre>
      {hiddenCharacters > 0 && (
        <p className="mt-2 text-muted">
          {hidden.filter(Boolean).join(", ")}. The full text is in {file} in the
          run folder.
        </p>
      )}
    </>
  )
}

const counted = (count: number, noun: string) =>
  `${count.toLocaleString("en-US")} ${noun}${count === 1 ? "" : "s"}`
