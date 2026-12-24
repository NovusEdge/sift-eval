import { Agentation } from "agentation"
import { AnimatePresence } from "motion/react"

import { PrunePanel } from "@/components/sift/PrunePanel"
import { ThemeProvider } from "@/components/theme-provider"
import { fetchSummary, fetchTrials } from "@/lib/api"
import { findingIn, type Route, useRoute, useSearch } from "@/lib/route"
import { useSettings } from "@/lib/settings"
import { useSettingsFiles } from "@/lib/settingsFile"
import { useApi } from "@/lib/useApi"
import { Agents } from "@/screens/Agents"
import { Dashboards } from "@/screens/Dashboards"
import { Eval } from "@/screens/Eval"
import { Experiments } from "@/screens/Experiments"
import { Failures } from "@/screens/Failures"
import { Overview } from "@/screens/Overview"
import { Settings } from "@/screens/Settings"
import { TrialPanel } from "@/screens/TrialPanel"
import { EvalDataContext } from "@/shell/evalData"
import { ScreenErrorBoundary } from "@/shell/ScreenErrorBoundary"
import { ScreenFrame } from "@/shell/ScreenFrame"
import { Sidebar } from "@/shell/Sidebar"

export function App() {
  const route = useRoute()
  const search = useSearch()
  const { settings } = useSettings()
  const summary = useApi(() => fetchSummary(), [], { refetchOnFocus: true })
  const trials = useApi(() => fetchTrials(), [], { refetchOnFocus: true })
  useSettingsFiles(summary.data?.suite)

  return (
    <ThemeProvider theme={settings.theme} mode={settings.mode}>
      <EvalDataContext value={{ summary, trials }}>
        <div className="flex">
          <Sidebar />
          <main className="min-w-0 flex-1">
            <ScreenErrorBoundary address={location.pathname + search}>
              <Screen route={route} search={search} />
            </ScreenErrorBoundary>
          </main>
        </div>
      </EvalDataContext>
      {import.meta.env.DEV && <PrunePanel />}
      {import.meta.env.DEV && <Agentation endpoint="http://localhost:4747" />}
    </ThemeProvider>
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
