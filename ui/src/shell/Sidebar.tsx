import { useContext } from "react"
import {
  Bot,
  ChartNoAxesColumn,
  FlaskConical,
  Grid2x2X,
  LayoutDashboard,
  LayoutGrid,
  type LucideIcon,
  Moon as MoonIcon,
  PanelLeftClose,
  PanelLeftOpen,
  Settings2,
  Sun,
  Workflow,
} from "lucide-react"

import { Moon, type MoonState } from "@/components/fabricui/moon"
import { Skeleton } from "@/components/fabricui/skeleton"
import { type EvalList, usesFixtures } from "@/lib/api"
import { hasHome } from "@/lib/data/evalList"
import { runningCount } from "@/lib/data/runProgress"
import {
  evalIn,
  Link,
  matchRoute,
  type ScreenPath,
  usePathname,
  useRoute,
} from "@/lib/route"
import {
  announceStoredText,
  textStore,
  useSettings,
  useStoredText,
} from "@/lib/settings"
import { useIsAnyRequestLoading } from "@/lib/useApi"
import { cn } from "@/lib/utils"

import { type EvalData, EvalDataContext } from "./evalData"
import { EvalNav } from "./EvalNav"
import { EvalSwitcher } from "./EvalSwitcher"
import { FadingText } from "./FadingText"
import { Logo } from "./Logo"
import { useRuns } from "./runs"
import { QUIET_ROW, ROW } from "./sidebarRow"
import { StarLink } from "./StarLink"

const collapsedStore = textStore("sift.sidebarCollapsed", () => localStorage)

type NavItem = {
  path: ScreenPath
  label: string
  icon: LucideIcon
}

const SCREENS: NavItem[] = [
  { path: "/", label: "Overview", icon: ChartNoAxesColumn },
  { path: "/dashboards", label: "Dashboards", icon: LayoutDashboard },
  { path: "/failures", label: "Failures", icon: Grid2x2X },
  { path: "/eval", label: "Eval", icon: Workflow },
  { path: "/agents", label: "Agents", icon: Bot },
  { path: "/experiments", label: "Experiments", icon: FlaskConical },
]
const SETTINGS: NavItem = {
  path: "/settings",
  label: "Settings",
  icon: Settings2,
}

/** Outside an `EvalDataContext`, on the home, it has no eval and so no screens. */
export function Sidebar({ list }: { list?: EvalList }) {
  const data = useContext(EvalDataContext)
  const isCollapsed = useStoredText(collapsedStore) === "true"

  function toggle() {
    collapsedStore.write(String(!isCollapsed))
    announceStoredText()
  }

  const rowHeight = isCollapsed ? "h-10" : "h-9"
  const listGap = cn(
    "flex flex-col transition-[gap] duration-200 motion-reduce:transition-none",
    isCollapsed ? "gap-2" : "gap-0.5"
  )
  const ToggleIcon = isCollapsed ? PanelLeftOpen : PanelLeftClose
  const toggleLabel = isCollapsed ? "Expand sidebar" : "Collapse sidebar"

  return (
    <aside
      className={cn(
        "sticky top-0 flex h-svh shrink-0 flex-col justify-between overflow-x-hidden overflow-y-auto border-r border-line px-4 pt-7 pb-6 transition-[width] duration-200 motion-reduce:transition-none",
        isCollapsed ? "w-18" : "w-58"
      )}
    >
      <div>
        {/* Clipped by its own box, so that the focus ring of a collapsed sidebar is not. */}
        <Link
          to="/"
          aria-label="sift: go to Overview"
          title="Overview"
          className="mb-6 flex overflow-hidden rounded-lg pl-2 outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Logo markOnly={isCollapsed} />
        </Link>
        {data ? (
          <>
            <EvalName data={data} list={list} isCollapsed={isCollapsed} />
            <nav aria-label="Screens" className={cn("mt-6", listGap)}>
              {SCREENS.map((item) =>
                item.path === "/eval" ? (
                  <EvalNav
                    key={item.path}
                    waiting={data.entry?.open_proposals ?? 0}
                    isCollapsed={isCollapsed}
                    className={rowHeight}
                  />
                ) : (
                  <NavLink
                    key={item.path}
                    item={item}
                    isCollapsed={isCollapsed}
                    className={rowHeight}
                  />
                )
              )}
            </nav>
          </>
        ) : (
          <p
            title="All evals"
            className={cn(ROW, "bg-raised font-medium", rowHeight)}
          >
            <LayoutGrid aria-hidden className="size-5 shrink-0 text-accent" />
            <FadingText isHidden={isCollapsed}>All evals</FadingText>
          </p>
        )}
      </div>
      <div className={listGap}>
        <StarLink className={cn(ROW, QUIET_ROW, rowHeight)}>
          <FadingText isHidden={isCollapsed}>Star on GitHub</FadingText>
        </StarLink>
        <ModeSwitch isCollapsed={isCollapsed} className={rowHeight} />
        {data && (
          <NavLink
            item={SETTINGS}
            isCollapsed={isCollapsed}
            className={rowHeight}
          />
        )}
        <button
          type="button"
          onClick={toggle}
          title={toggleLabel}
          className={cn(ROW, QUIET_ROW, "cursor-pointer", rowHeight)}
        >
          <ToggleIcon aria-hidden className="size-5 shrink-0" />
          <FadingText isHidden={isCollapsed}>{toggleLabel}</FadingText>
        </button>
      </div>
    </aside>
  )
}

/** Named after the mode a click switches to. */
function ModeSwitch({
  isCollapsed,
  className,
}: {
  isCollapsed: boolean
  className: string
}) {
  const { settings, updateSettings } = useSettings()
  const next = settings.mode === "dark" ? "light" : "dark"
  const Icon = next === "light" ? Sun : MoonIcon
  const label = next === "light" ? "Light mode" : "Dark mode"

  return (
    <button
      type="button"
      onClick={() => updateSettings({ mode: next })}
      title={label}
      className={cn(ROW, QUIET_ROW, "cursor-pointer", className)}
    >
      <Icon aria-hidden className="size-5 shrink-0" />
      <FadingText isHidden={isCollapsed}>{label}</FadingText>
    </button>
  )
}

/** The eval's name: a switcher when several are served. */
function EvalName({
  data: { summary, trials },
  list,
  isCollapsed: isHidden,
}: {
  data: EvalData
  list: EvalList | undefined
  isCollapsed: boolean
}) {
  const { settings } = useSettings()
  const isLoading = useIsAnyRequestLoading()
  const failedRefetch = [summary, trials].find(
    ({ data, error }) => data && error
  )
  const current = evalIn(usePathname())
  const name = summary.data?.suite
  const running = runningCount(useRuns().batches)

  let activity = "Idle"
  let moonState: MoonState = "idle"
  if (running) {
    activity = `Running: ${running.finished} of ${running.planned} trials finished`
    // A run lasts for hours, and "thinking" hides the whole face for part of each cycle.
    moonState = "searching"
  } else if (isLoading) {
    activity = "Loading"
    moonState = "thinking"
  } else if (failedRefetch) {
    activity = `Could not refresh: ${failedRefetch.error?.message}`
  }

  const moon = (
    <span className="flex shrink-0">
      <Moon
        // It caches its colours by the name of the preset, which a change of mode keeps.
        key={settings.mode}
        size={28}
        state={moonState}
        label={activity}
        title={isHidden && name ? `${name}: ${activity}` : activity}
      />
    </span>
  )
  // The switcher is the way to the home, so it is drawn wherever there is one.
  if (current !== null && list && hasHome(list)) {
    return (
      <EvalSwitcher
        evals={list.evals}
        current={current}
        isCollapsed={isHidden}
        mark={moon}
      />
    )
  }

  return (
    // Padding and gap put the 28px moon on the centre line of the rows' 20px icons, and
    // the name where their labels start.
    <div className="flex min-h-7 items-center gap-2 overflow-hidden px-1.5">
      {moon}
      <FadingText isHidden={isHidden}>
        {summary.loading ? (
          <Skeleton width={120} />
        ) : (
          <span title={name} className="font-mono text-base">
            {name}
          </span>
        )}
        {usesFixtures() && (
          <span className="block font-mono text-xs text-muted">
            sample data
          </span>
        )}
      </FadingText>
    </div>
  )
}

function NavLink({
  item: { path, label, icon: Icon },
  isCollapsed,
  className,
}: {
  item: NavItem
  isCollapsed: boolean
  className: string
}) {
  const { screen } = useRoute()
  // A trial counts as part of Failures.
  const openScreen = screen === "trial" ? "failures" : screen
  const isCurrent = openScreen === matchRoute(path).screen

  return (
    <Link
      to={path}
      title={label}
      aria-current={isCurrent ? "page" : undefined}
      className={cn(
        ROW,
        isCurrent ? "bg-raised font-medium text-text" : QUIET_ROW,
        className
      )}
    >
      <Icon
        aria-hidden
        className={cn("size-5 shrink-0", isCurrent && "text-accent")}
      />
      <FadingText isHidden={isCollapsed}>{label}</FadingText>
    </Link>
  )
}
