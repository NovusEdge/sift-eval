import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"

import { IntentView } from "./IntentCard"

describe("IntentView", () => {
  // Task notes show only when open, and no measured cut would offer to open a short text.
  it("can be opened when only the task notes are folded away", () => {
    const markup = renderToStaticMarkup(
      <IntentView
        intent={{ shared: "", tasks: [{ task: "refund", text: "Once." }] }}
      />
    )
    expect(markup).toContain('aria-expanded="false"')
  })
})
