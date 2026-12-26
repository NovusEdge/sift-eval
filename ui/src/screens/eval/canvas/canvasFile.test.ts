import { afterEach, describe, expect, it, vi } from "vitest"

import { EMPTY_CANVAS, type CanvasDoc, type SketchCard } from "./canvasDoc"
import { createCanvasSaver, rebaseCanvas, unsavedCanvas } from "./canvasFile"

const card = (id: string, title = id): SketchCard => ({
  id,
  kind: "task",
  title,
  text: "",
  x: 0,
  y: 0,
  pinned_to: null,
})
const doc = (...cards: SketchCard[]): CanvasDoc => ({
  version: 1,
  cards,
  links: [],
})
const idsOf = ({ cards }: CanvasDoc) => cards.map(({ id }) => id)

type Save = Parameters<typeof createCanvasSaver>[0]["save"]

function saverWith(save: Save, stored = doc(card("c-9"))) {
  const onReloaded = vi.fn()
  const onError = vi.fn()
  const saver = createCanvasSaver({
    save,
    load: () => Promise.resolve({ doc: stored, tag: "t2" }),
    tag: "t1",
    onReloaded,
    onError,
    rebase: rebaseCanvas,
    base: EMPTY_CANVAS,
    delayMs: 500,
  })
  return { saver, onReloaded, onError }
}

afterEach(() => void vi.useRealTimers())

describe("rebaseCanvas", () => {
  it("conflict reloads and keeps the local change", () => {
    const base = doc(card("c-1"))
    const stored = doc(card("c-1"), card("c-2")) // another tab added c-2
    const local = doc(card("c-1", "renamed"), card("c-3")) // this tab renamed c-1 and added c-3
    expect(
      rebaseCanvas(stored, local, base).cards.map(({ id, title }) => [
        id,
        title,
      ])
    ).toEqual([
      ["c-1", "renamed"],
      ["c-2", "c-2"],
      ["c-3", "c-3"],
    ])
  })

  it("a card removed here goes from the stored one too", () => {
    expect(
      rebaseCanvas(
        doc(card("c-1"), card("c-2")),
        doc(card("c-2")),
        doc(card("c-1"), card("c-2"))
      ).cards
    ).toEqual([card("c-2")])
  })

  it("keeps a card that one side edited and the other removed", () => {
    const base = doc(card("c-1"), card("c-2"))
    const rewritten = card("c-1", "rewritten")
    const without = doc(card("c-2"))
    const withEdit = doc(rewritten, card("c-2"))
    expect(rebaseCanvas(without, withEdit, base).cards).toEqual([
      card("c-2"),
      rewritten,
    ])
    expect(rebaseCanvas(withEdit, without, base).cards).toEqual([
      rewritten,
      card("c-2"),
    ])
  })

  it("drops a link added here to a card removed there", () => {
    const base = doc(card("c-1"), card("c-2"))
    const local = {
      ...base,
      links: [{ id: "l-1", from: "c-1", to: "c-2", label: "" }],
    }
    expect(rebaseCanvas(doc(card("c-1")), local, base).links).toEqual([])
  })
})

describe("unsavedCanvas", () => {
  afterEach(() => unsavedCanvas.dismiss())

  it("holds a failed save until a later one of that eval succeeds", () => {
    const listener = vi.fn()
    const unsubscribe = unsavedCanvas.subscribe(listener)
    unsavedCanvas.failed("a", new Error("gone"))
    unsavedCanvas.saved("b")
    expect(unsavedCanvas.get()).toEqual({ evalName: "a", message: "gone" })
    unsavedCanvas.saved("a")
    expect(unsavedCanvas.get()).toBeNull()
    expect(listener).toHaveBeenCalledTimes(2)
    unsubscribe()
  })
})

describe("createCanvasSaver", () => {
  it("saves the last change once, and retries after a conflict", async () => {
    vi.useFakeTimers()
    const save = vi
      .fn<Save>()
      .mockResolvedValueOnce({ conflict: true })
      .mockResolvedValueOnce({ tag: "t3" })
    const { saver, onReloaded } = saverWith(save)
    saver.change(doc(card("c-1")))
    saver.change(doc(card("c-1"), card("c-2")))
    await vi.advanceTimersByTimeAsync(500)
    await saver.flush()
    expect(save).toHaveBeenCalledTimes(2)
    expect(save.mock.calls[1][1]).toBe("t2")
    expect(idsOf(save.mock.calls[1][0])).toEqual(["c-9", "c-1", "c-2"])
    expect(onReloaded).toHaveBeenCalledTimes(1)
  })

  it("keeps a change made while the refused save was on its way", async () => {
    let refuse = () => {}
    const refused = new Promise<{ conflict: true }>((resolve) => {
      refuse = () => resolve({ conflict: true })
    })
    const save = vi
      .fn<Save>()
      .mockReturnValueOnce(refused)
      .mockResolvedValue({ tag: "t3" })
    const { saver } = saverWith(save)
    saver.change(doc(card("c-1")))
    const flushed = saver.flush()
    saver.change(doc(card("c-1"), card("c-2")))
    refuse()
    await flushed
    expect(save).toHaveBeenCalledTimes(2)
    expect(idsOf(save.mock.calls[1][0])).toEqual(["c-9", "c-1", "c-2"])
  })

  it("sends the rebased document again after its retry failed", async () => {
    const save = vi
      .fn<Save>()
      .mockResolvedValueOnce({ conflict: true })
      .mockRejectedValueOnce(new Error("gone"))
      .mockResolvedValue({ tag: "t3" })
    const { saver, onError } = saverWith(save)
    saver.change(doc(card("c-1")))
    await saver.flush()
    expect(onError).toHaveBeenCalledTimes(1)
    await saver.flush()
    expect(idsOf(save.mock.calls[2][0])).toEqual(["c-9", "c-1"])
    expect(save.mock.calls[2][1]).toBe("t2")
  })

  it("reports a second conflict instead of retrying for ever", async () => {
    const save = vi.fn<Save>().mockResolvedValue({ conflict: true })
    const { saver, onError } = saverWith(save)
    saver.change(doc(card("c-1")))
    await saver.flush()
    expect(save).toHaveBeenCalledTimes(2)
    expect(onError).toHaveBeenCalledTimes(1)
  })
})
