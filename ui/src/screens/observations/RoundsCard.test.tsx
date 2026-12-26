import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"

import type { RoundList } from "@/lib/api"

import { RoundsView } from "./RoundsCard"

const render = (list: RoundList) =>
  renderToStaticMarkup(
    <RoundsView
      list={list}
      error={null}
      isAsking={false}
      proposalIds={new Map()}
      onAsk={() => {}}
    />
  )

const empty: RoundList = {
  grader: "default",
  batch_id: null,
  rounds: [],
  running: false,
}

describe("RoundsView", () => {
  it("has no table for an eval with no rounds", () => {
    const markup = render(empty)
    expect(markup).not.toContain("<ul")
    expect(markup).not.toContain('role="status"')
  })

  it("says that grading runs, and shows what ended the last one", () => {
    const markup = render({ ...empty, running: true, error: "no key" })
    expect(markup).toContain('role="status"')
    expect(markup).toContain('role="alert"')
  })
})
