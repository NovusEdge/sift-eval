import { Agentation } from "agentation"
import { useEffect, useEffectEvent } from "react"

import { ThemeProvider } from "@/components/theme-provider"
import {
  ApiError,
  type EvalEntry,
  type EvalList,
  fetchAgentList,
  fetchEvalList,
  fetchSummary,
  fetchTrials,
} from "@/lib/api"
import { redirectFrom } from "@/lib/data/evalList"
import { useLiveApi, useOnChange } from "@/lib/live"
import {
  evalIn,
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
import { type ApiState, refetchWhatCanGoStale, useApi } from "@/lib/useApi"
import { Agents } from "@/screens/Agents"
import { Dashboards } from "@/screens/Dashboards"
import { Eval } from "@/screens/Eval"
import {
  UndecidedContext,
  useUndecidedReport,
} from "@/screens/eval/blindSpots/useUndecidedReport"
import { Experiments } from "@/screens/Experiments"
import { Failures } from "@/screens/Failures"
import { Home } from "@/screens/Home"
import { Observations } from "@/screens/Observations"
import { Overview } from "@/screens/Overview"
import { ProposalScreen } from "@/screens/proposals/ProposalScreen"
import { Proposals } from "@/screens/proposals/Proposals"
import { RequestScreen } from "@/screens/proposals/RequestScreen"
import { Settings } from "@/screens/Settings"
import { TrialScreen } from "@/screens/trial/TrialScreen"
import { AgentsContext } from "@/shell/connectedAgents"
import { EvalDataContext } from "@/shell/evalData"
import { RunsContext, useRunsData } from "@/shell/runs"
import { ScreenErrorBoundary } from "@/shell/ScreenErrorBoundary"
import { ScreenFrame } from "@/shell/ScreenFrame"
import { Sidebar } from "@/shell/Sidebar"

type Evals = ApiState<EvalList> & {
  refetch: (change?: (list: EvalList) => EvalList) => void
}

export function App() {
  const evalName = evalIn(usePathname())
  const { settings } = useSettings()
  // Live, for the number of proposals that wait on each eval.
  const evals = useLiveApi(() => fetchEvalList(), [], "proposals")
  const agents = useLiveApi(() => fetchAgentList(), [], "agents")
  // A trial saved or graded changes figures on every screen.
  useOnChange("trials", refetchWhatCanGoStale)

  // The home shows figures, which are older than the visit to an eval.
  const refreshEvals = useEffectEvent(() => {
    if (evals.data) evals.refetch()
  })
  // A batch that ends changes no trial, and the card left it out while it ran.
  useOnChange("batches", () => {
    if (evals.data) evals.refetch()
  })
  const isOutsideEvals = evalName === null
  useEffect(() => {
    if (isOutsideEvals) refreshEvals()
  }, [isOutsideEvals])

  return (
    <ThemeProvider theme={settings.theme} mode={settings.mode}>
      <AgentsContext
        value={{
          agents: agents.data?.agents ?? [],
          started: agents.data?.started ?? null,
          evals: evals.data?.evals ?? [],
          isKnown: !agents.loading && !evals.loading,
        }}
      >
        {evalName === null ? (
          <OutsideEvals evals={evals} />
        ) : (
          <EvalApp evalName={evalName} evals={evals} />
        )}
      </AgentsContext>
      {import.meta.env.DEV && <Agentation endpoint="http://localhost:4747" />}
    </ThemeProvider>
  )
}

/** The home, and every address that names no eval. */
function OutsideEvals({ evals }: { evals: Evals }) {
  const pathname = usePathname()
  const redirect = redirectFrom(pathname, evals.data)
  // The new eval goes into the list at once: its first screen reads its entry there.
  const addEval = (entry: EvalEntry) =>
    evals.refetch((list) => ({ ...list, evals: [...list.evals, entry] }))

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
        <Home evals={evals} onCreated={addEval} />
      </main>
    </div>
  )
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
  const runs = useRunsData(evalName)
  const entry = evals.data?.evals.find((listed) => listed.name === evalName)
  const undecided = useUndecidedReport(
    evalName,
    route.screen === "eval" ||
      route.screen === "eval-canvas" ||
      route.screen === "blind-spots"
  )

  const isUnknown =
    !summary.data &&
    summary.error instanceof ApiError &&
    summary.error.code === "eval_not_found"
  if (isUnknown) return <UnknownEval evalName={evalName} />

  return (
    <EvalDataContext value={{ summary, trials, entry }}>
      <UndecidedContext value={undecided}>
        <RunsContext value={runs}>
          <div className="flex">
            <Sidebar list={evals.data ?? undefined} />
            {/* The sidebar stays through a switch, so the switcher keeps focus. */}
            <main key={evalName} className="min-w-0 flex-1">
              <ScreenErrorBoundary address={location.pathname + search}>
                <Screen route={route} search={search} />
              </ScreenErrorBoundary>
            </main>
          </div>
        </RunsContext>
      </UndecidedContext>
    </EvalDataContext>
  )
}

function UnknownEval({ evalName }: { evalName: string }) {
  return (
    <div className="flex">
      <Sidebar />
      <main className="min-w-0 flex-1">
        <ScreenFrame
          title="Not found"
          showFilters={false}
          hasRequestBar={false}
        >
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
    case "observations":
      return <Observations />
    case "failures":
      return <Failures />
    case "trial":
      return (
        <TrialScreen
          task={route.task}
          configSlug={route.configSlug}
          trialId={route.trialId}
          findingId={findingIn(search) ?? undefined}
        />
      )
    case "eval":
    case "eval-canvas":
    case "blind-spots":
      return <Eval view={route.screen} />
    case "proposals":
      return <Proposals />
    case "proposal":
      return <ProposalScreen key={route.id} id={route.id} />
    case "request":
      return <RequestScreen key={route.id} id={route.id} />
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
