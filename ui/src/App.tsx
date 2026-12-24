import { Agentation } from "agentation"

import { ThemeProvider } from "@/components/theme-provider"
import { fetchSummary, fetchTrials } from "@/lib/api"
import { type Route, useRoute } from "@/lib/route"
import { useSettings } from "@/lib/settings"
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
import { ScreenFrame } from "@/shell/ScreenFrame"
import { Sidebar } from "@/shell/Sidebar"

export function App() {
  const route = useRoute()
  const { settings } = useSettings()
  const summary = useApi(() => fetchSummary(), [])
  const trials = useApi(() => fetchTrials(), [])

  return (
    <ThemeProvider theme={settings.theme}>
      <EvalDataContext value={{ summary, trials }}>
        <div className="flex">
          <Sidebar />
          <main className="min-w-0 flex-1">
            <Screen route={route} />
          </main>
        </div>
      </EvalDataContext>
      {import.meta.env.DEV && <Agentation endpoint="http://localhost:4747" />}
    </ThemeProvider>
  )
}

function Screen({ route }: { route: Route }) {
  switch (route.screen) {
    case "overview":
      return <Overview />
    // One branch for both, so Failures stays mounted while a trial opens and closes.
    case "failures":
    case "trial":
      return (
        <>
          <Failures />
          {route.screen === "trial" && (
            <TrialPanel
              task={route.task}
              configSlug={route.configSlug}
              trialId={route.trialId}
            />
          )}
        </>
      )
    case "eval":
      return <Eval />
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
