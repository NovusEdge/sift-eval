import type { Proposal } from "@/lib/api"

import { counted } from "./outcomes"
import { Section } from "./parts"

/** The known runs that accepting the change made of its examples, or of the reference patch
 * of a new task. */
export function KeptExamples({
  kept,
  isReference = false,
}: {
  kept: Proposal["kept_examples"]
  isReference?: boolean
}) {
  if (!kept) return null
  const notKept = Object.entries(kept.not_kept ?? {})
  const names = kept.kept ?? []
  if (names.length + notKept.length === 0) return null
  return (
    <Section
      title={
        isReference
          ? "Reference patch kept as a known run"
          : "Examples kept as known runs"
      }
    >
      <div className="flex flex-col gap-4 leading-normal wrap-anywhere">
        {names.length > 0 && (
          <ul className="flex flex-col gap-1 font-mono">
            {names.map((name) => (
              <li key={name}>{name}</li>
            ))}
          </ul>
        )}
        {notKept.length > 0 && (
          <div>
            <p className="font-medium">
              {isReference
                ? "The reference patch"
                : counted(notKept.length, "example")}{" "}
              could not be kept
            </p>
            <ul className="mt-1 flex flex-col gap-1">
              {notKept.map(([trial, why]) => (
                <li key={trial}>
                  <span className="font-mono">{trial}</span>{" "}
                  <span className="text-muted">{why}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Section>
  )
}
