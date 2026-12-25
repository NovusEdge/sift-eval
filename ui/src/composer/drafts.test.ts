import { expect, it } from "vitest"

import { clearSent, drafts } from "./drafts"

it("keeps the chosen agent when the message has gone", () => {
  drafts.change("shop", { text: "Be stricter", to: "12-ab" })
  clearSent("shop", drafts.read("shop"))
  expect(drafts.read("shop")).toMatchObject({ text: "", to: "12-ab" })
})
