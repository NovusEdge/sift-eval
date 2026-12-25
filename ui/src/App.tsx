import { Agentation } from "agentation"
import { AnimatePresence } from "motion/react"
import { useEffect, useEffectEvent } from "react"

import { ThemeProvider } from "@/components/theme-provider"
import {
  ApiError,
  type EvalEntry,
  fetchEvals,
  fetchSummary,
  fetchTrials,
} from "@/lib/api"
import {
  evalIn,
  evalPath,
  findingIn,
  Link,
  navigate,
  type Route,
  usePathname,
  useRoute,
  useSearch,
} from "@/lib/route"
import { useSettings } from "@/lib/settings"
import { useSettingsFiles } from "@/lib/settingsFile"
import { type ApiState, useApi } from "@/lib/useApi"
import { Agents } from "@/screens/Agents"
import { Dashboards } from "@/screens/Dashboards"
import { Eval } from "@/screens/Eval"
import { Experiments } from "@/screens/Experiments"
import { Failures } from "@/screens/Failures"
import { Home } from "@/screens/Home"
import { Overview } from "@/screens/Overview"
import { Settings } from "@/screens/Settings"
import { TrialPanel } from "@/screens/TrialPanel"
import { EvalDataContext } from "@/shell/evalData"
import { ScreenErrorBoundary } from "@/shell/ScreenErrorBoundary"
import { ScreenFrame } from "@/shell/ScreenFrame"
import { Sidebar } from "@/shell/Sidebar"

type Evals = ApiState<EvalEntry[]>

export function App() {
  const evalName = evalIn(usePathname())
  const { settings } = useSettings()
  const evals = useApi(() => fetchEvals(), [], { refetchOnFocus: true })

  // The home shows figures, which are older than the visit to an eval.
  const refreshEvals = useEffectEvent(() => {
    if (evals.data) evals.refetch()
  })
  const isOutsideEvals = evalName === null
  useEffect(() => {
    if (isOutsideEvals) refreshEvals()
  }, [isOutsideEvals])

  return (
    <ThemeProvider theme={settings.theme} mode={settings.mode}>
      {evalName === null ? (
        <OutsideEvals evals={evals} />
      ) : (
        <EvalApp evalName={evalName} evals={evals} />
      )}
      {import.meta.env.DEV && <Agentation endpoint="http://localhost:4747" />}
    </ThemeProvider>
  )
}

/** The home, and every address that names no eval. */
function OutsideEvals({ evals }: { evals: Evals }) {
  const pathname = usePathname()
  const redirect = redirectFrom(pathname, evals.data)

  useEffect(() => {
    if (redirect === null) return
    // With one eval the address is an older one of the same screen, so its filters hold.
    navigate(redirect, { replace: true, leavesEval: redirect === "/" })
  }, [redirect])

  const isAwaitingList = pathname !== "/" && !evals.data && !evals.error
  if (redirect !== null || isAwaitingList) return null
  return (
    <div className="flex">
      <Sidebar />
      <main className="min-w-0 flex-1">
        <Home evals={evals} />
      </main>
    </div>
  )
}

/**
 * Where an address without an eval goes: into the eval when one is served, at the same
 * screen, and to the home when several are. Null where it stays.
 */
function redirectFrom(
  pathname: string,
  evals: EvalEntry[] | null
): string | null {
  if (!evals) return null
  const only = evals.length === 1 ? evals[0].name : null
  if (only !== null) return evalPath(only, pathname)
  return pathname === "/" ? null : "/"
}

function EvalApp({ evalName, evals }: { evalName: string; evals: Evals }) {
  const route = useRoute()
  const search = useSearch()
  // Keyed by the eval's name, so a switch drops the other eval's data at once.
  const summary = useApi(() => fetchSummary(), [evalName], {
    refetchOnFocus: true,
  })
  const trials = useApi(() => fetchTrials(), [evalName], {
    refetchOnFocus: true,
  })
  useSettingsFiles(summary.data?.suite)

  const isUnknown =
    !summary.data &&
    summary.error instanceof ApiError &&
    summary.error.code === "eval_not_found"
  if (isUnknown) return <UnknownEval evalName={evalName} />

  return (
    <EvalDataContext value={{ summary, trials }}>
      <div className="flex">
        <Sidebar evals={evals.data ?? undefined} />
        {/* The sidebar stays through a switch, so the switcher keeps focus. */}
        <main key={evalName} className="min-w-0 flex-1">
          <ScreenErrorBoundary address={location.pathname + search}>
            <Screen route={route} search={search} />
          </ScreenErrorBoundary>
        </main>
      </div>
    </EvalDataContext>
  )
}

function UnknownEval({ evalName }: { evalName: string }) {
  return (
    <div className="flex">
      <Sidebar />
      <main className="min-w-0 flex-1">
        <ScreenFrame title="Not found" showFilters={false}>
          <div className="m-auto flex flex-col items-center gap-3">
            <p className="text-muted">
              No eval named <span className="font-mono">{evalName}</span>
            </p>
            <Link
              to="/"
              leavesEval
              className="rounded-sm text-accent underline outline-ring focus-visible:outline-2"
            >
              All evals
            </Link>
          </div>
        </ScreenFrame>
      </main>
    </div>
  )
}

function Screen({ route, search }: { route: Route; search: string }) {
  switch (route.screen) {
    case "overview":
      return <Overview />
    // One branch for both, so Failures stays mounted while a trial opens and closes.
    case "failures":
    case "trial":
      return (
        <>
          <Failures />
          <AnimatePresence>
            {route.screen === "trial" && (
              // A key built from the trial would replay the slide on previous and next.
              <TrialPanel
                key="trial"
                task={route.task}
                configSlug={route.configSlug}
                trialId={route.trialId}
                // A prop, so the panel keeps it while it slides out.
                findingId={findingIn(search) ?? undefined}
              />
            )}
          </AnimatePresence>
        </>
      )
    case "eval":
    case "blind-spots":
      return <Eval view={route.screen} />
    case "agents":
      return <Agents />
    case "experiments":
      return <Experiments />
    case "dashboards":
      return <Dashboards />
    case "settings":
      return <Settings />
    case "not-found":
      return (
        <ScreenFrame
          title="Not found"
          showFilters={false}
          empty={`There is no screen at ${location.pathname}.`}
        />
      )
  }
}

export default App
