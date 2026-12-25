import { Link } from "@/lib/route"
import { cn } from "@/lib/utils"

const VIEWS = [
  { screen: "eval", path: "/eval", label: "Checks and tasks" },
  { screen: "blind-spots", path: "/eval/blind-spots", label: "Blind spots" },
] as const

/** `eval-canvas` draws the first tab's content another way, so it has no tab of its own. */
export type EvalView = (typeof VIEWS)[number]["screen"] | "eval-canvas"

export function EvalViews({
  view,
  toDecide,
}: {
  view: EvalView
  /** Null until it is known. */
  toDecide: number | null
}) {
  const tab = view === "eval-canvas" ? "eval" : view
  return (
    <nav aria-label="Eval views" className="flex gap-6 border-b border-line">
      {VIEWS.map(({ screen, path, label }) => (
        <Link
          key={screen}
          to={path}
          aria-current={screen === tab ? "page" : undefined}
          className={cn(
            "-mb-px flex gap-2 border-b-2 py-2 text-sm outline-ring focus-visible:outline-2",
            screen === tab
              ? "border-accent text-text"
              : "border-transparent text-muted hover:text-text"
          )}
        >
          {label}
          {screen === "blind-spots" && !!toDecide && (
            <span className="font-mono text-undecided">
              {toDecide}
              <span className="sr-only"> to decide</span>
            </span>
          )}
        </Link>
      ))}
    </nav>
  )
}
