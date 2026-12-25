import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { subscribeToChanges } from "./live"

class FakeEventSource {
  static opened: FakeEventSource[] = []
  isClosed = false
  onmessage: ((event: { data: string }) => void) | null = null
  constructor() {
    FakeEventSource.opened.push(this)
  }
  close() {
    this.isClosed = true
  }
  send(changed: string[]) {
    this.onmessage?.({ data: JSON.stringify({ changed }) })
  }
}

const page = Object.assign(new EventTarget(), { hidden: false })
const setHidden = (hidden: boolean) => {
  page.hidden = hidden
  page.dispatchEvent(new Event("visibilitychange"))
}
const openStreams = () => FakeEventSource.opened.filter((s) => !s.isClosed)

let unsubscribe: (() => void)[] = []
const subscribe = (kind: "agents" | "proposals", onChange = () => {}) => {
  const stop = subscribeToChanges(kind, onChange)
  unsubscribe.push(stop)
  return stop
}

beforeEach(() => {
  FakeEventSource.opened = []
  page.hidden = false
  vi.stubGlobal("EventSource", FakeEventSource)
  vi.stubGlobal("document", page)
  vi.stubGlobal("location", { search: "" })
})

afterEach(() => {
  unsubscribe.forEach((stop) => stop())
  unsubscribe = []
  vi.unstubAllGlobals()
})

describe("the page's event stream", () => {
  it("is one for every listener, and closes with the last", () => {
    const first = subscribe("agents")
    const second = subscribe("proposals")
    expect(FakeEventSource.opened).toHaveLength(1)

    first()
    expect(openStreams()).toHaveLength(1)
    second()
    expect(openStreams()).toHaveLength(0)
  })

  it("is closed while the tab is hidden and opened again when it shows", () => {
    subscribe("agents")
    setHidden(true)
    expect(openStreams()).toHaveLength(0)
    setHidden(false)
    expect(openStreams()).toHaveLength(1)
    expect(FakeEventSource.opened).toHaveLength(2)
  })

  it("calls only the listeners of the kind that changed", () => {
    const agents = vi.fn()
    const proposals = vi.fn()
    subscribe("agents", agents)
    subscribe("proposals", proposals)
    openStreams()[0].send(["proposals"])
    expect(proposals).toHaveBeenCalledOnce()
    expect(agents).not.toHaveBeenCalled()
  })
})
