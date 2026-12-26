import { diffLines } from "@/screens/failures/diffLines"
import { printableCode } from "@/lib/data/undecided"
import { cn } from "@/lib/utils"

import { Section } from "./parts"

const LINE_STYLE = {
  file: "pt-3 text-text first:pt-0",
  header: "text-muted",
  hunk: "text-accent",
  added: "bg-pass/15",
  removed: "bg-fail/15",
  context: "text-muted",
}

/** The diff that solves a proposed task. It is tried, and no file of the eval gets it. */
export function ReferencePatch({ patch }: { patch: string }) {
  return (
    <Section
      title="Reference patch"
      detail="Solves the task, to show that the grader can pass it"
    >
      <div className="overflow-hidden rounded-xl border border-line py-2 font-mono text-xs leading-5">
        {diffLines(patch).map(({ kind, text }, index) => (
          <div
            key={index}
            className={cn(
              "px-3 wrap-anywhere whitespace-pre-wrap",
              LINE_STYLE[kind]
            )}
          >
            {printableCode(text.replace(/\r$/, "")) || " "}
          </div>
        ))}
      </div>
    </Section>
  )
}
