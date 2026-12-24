import type { CheckTally } from "@/lib/api"

export type CheckCount = { name: string } & Pick<
  CheckTally,
  "fail" | "uncertain"
>

/**
 * One bar for each check, in the order given. Plain HTML, because dither-kit draws
 * vertical bars only.
 */
export function CheckBars({
  checks,
  note,
  onBarClick,
}: {
  checks: CheckCount[]
  /** Added to the title of every bar, such as which trials the counts cover. */
  note?: string
  onBarClick?: (check: string) => void
}) {
  const longest = Math.max(
    1,
    ...checks.map(({ fail, uncertain }) => fail + uncertain)
  )

  return (
    // The padding keeps a focused bar's outline inside the scrolling box.
    <ul className="-m-1 flex max-h-full flex-col gap-4 overflow-y-auto p-1 font-mono text-sm">
      {checks.map((check) => {
        const { name, fail, uncertain } = check
        const summary = `${name}: ${fail} failed, ${uncertain} undecided${note ? `, ${note}` : ""}`
        if (!onBarClick) {
          return (
            <li key={name} title={summary}>
              <CheckBar check={check} longest={longest} />
            </li>
          )
        }
        const label = `Open the trials behind ${summary}`
        return (
          <li key={name}>
            <button
              type="button"
              title={label}
              aria-label={label}
              onClick={() => onBarClick(name)}
              className="block w-full cursor-pointer rounded-sm text-left outline-ring hover:bg-raised focus-visible:outline-2"
            >
              <CheckBar check={check} longest={longest} />
            </button>
          </li>
        )
      })}
    </ul>
  )
}

function CheckBar({
  check: { name, fail, uncertain },
  longest,
}: {
  check: CheckCount
  /** The count that fills the whole width. */
  longest: number
}) {
  const widthOf = (count: number) => `${(count / longest) * 100}%`
  return (
    <span className="flex flex-col gap-2">
      <span className="flex justify-between gap-4">
        <span className="truncate">{name}</span>
        <span className="whitespace-nowrap">
          {fail}
          <span className="sr-only"> failed</span>
          {uncertain > 0 && (
            <span className="text-undecided">
              {" + "}
              {uncertain}
              <span className="sr-only"> undecided</span>
            </span>
          )}
        </span>
      </span>
      <span className="flex h-3.5 gap-[3px]">
        <span className="bg-fail" style={{ width: widthOf(fail) }} />
        {uncertain > 0 && (
          <span
            className="border-2 border-undecided"
            style={{ width: widthOf(uncertain) }}
          />
        )}
      </span>
    </span>
  )
}
