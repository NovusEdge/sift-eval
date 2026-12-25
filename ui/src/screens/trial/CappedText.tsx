import { cn } from "@/lib/utils"
import { firstPart } from "@/screens/failures/trialText"

const counted = (count: number, noun: string) =>
  `${count.toLocaleString("en-US")} ${noun}${count === 1 ? "" : "s"}`

/**
 * The first 500 lines or 50,000 characters of a text, and how much is left out. Drawing all of
 * a text of several megabytes blocks the page.
 */
export function CappedText({
  text,
  file,
  className,
}: {
  text: string
  /** The file of the run folder that holds the text in full. */
  file?: string
  className?: string
}) {
  const { shown, hiddenLines, hiddenCharacters } = firstPart(text)
  return (
    <>
      <pre
        className={cn("font-mono wrap-anywhere whitespace-pre-wrap", className)}
      >
        {shown}
      </pre>
      {hiddenCharacters > 0 && (
        <p className="mt-2 font-mono text-xs text-muted">
          {hiddenLines > 0
            ? counted(hiddenLines, "more line")
            : counted(hiddenCharacters, "more character")}
          {file && ` · ${file} in run folder`}
        </p>
      )}
    </>
  )
}
