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
}: {
  checks: CheckCount[]
  /** Added to the title of every bar, such as which trials the counts cover. */
  note?: string
}) {
  const longest = Math.max(
    1,
    ...checks.map(({ fail, uncertain }) => fail + uncertain)
  )
  const widthOf = (count: number) => `${(count / longest) * 100}%`

  return (
    <ul className="flex max-h-full flex-col gap-4 overflow-y-auto font-mono text-sm">
      {checks.map(({ name, fail, uncertain }) => (
        <li
          key={name}
          title={`${name}: ${fail} failed, ${uncertain} undecided${note ? `, ${note}` : ""}`}
          className="flex flex-col gap-2"
        >
          <div className="flex justify-between gap-4">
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
          </div>
          <div className="flex h-3.5 gap-[3px]">
            <span className="bg-fail" style={{ width: widthOf(fail) }} />
            {uncertain > 0 && (
              <span
                className="border-2 border-undecided"
                style={{ width: widthOf(uncertain) }}
              />
            )}
          </div>
        </li>
      ))}
    </ul>
  )
}
