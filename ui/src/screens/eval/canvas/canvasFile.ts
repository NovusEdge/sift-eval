import {
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react"

import { ApiError, fetchCanvas, saveCanvas, usesFixtures } from "@/lib/api"
import { useApi } from "@/lib/useApi"

import { parseCanvas, type CanvasDoc } from "./canvasDoc"

type Saved = { tag: string } | { conflict: true }

export type CanvasSaver = {
  /** Queue the latest document; saves at most every 500 ms, the last one wins. */
  change(doc: CanvasDoc): void
  /** Resolves when nothing is waiting. */
  flush(): Promise<void>
}

export function createCanvasSaver({
  save,
  load,
  tag,
  onReloaded,
  onError,
  rebase,
  base,
  delayMs = 500,
}: {
  save: (doc: CanvasDoc, tag: string) => Promise<Saved>
  load: () => Promise<{ doc: unknown; tag: string }>
  tag: string
  /** Called with the document to show after a conflict: the stored one with the local change reapplied. */
  onReloaded: (doc: CanvasDoc) => void
  onError: (error: unknown) => void
  rebase: (stored: CanvasDoc, local: CanvasDoc, base: CanvasDoc) => CanvasDoc
  base: CanvasDoc
  delayMs?: number
}): CanvasSaver {
  let pending: CanvasDoc | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let running: Promise<void> | null = null

  async function saveOnce(doc: CanvasDoc) {
    let sent = doc
    try {
      let answer = await save(sent, tag)
      if ("conflict" in answer) {
        const loaded = await load()
        const stored = parseCanvas(loaded.doc)
        // A change made while waiting is newer than what was refused.
        sent = rebase(stored, pending ?? sent, base)
        pending = null
        base = stored
        tag = loaded.tag
        onReloaded(sent)
        answer = await save(sent, tag)
        if ("conflict" in answer) {
          throw new Error(
            "The canvas changed again while saving. Your next change saves it."
          )
        }
      }
      base = sent
      tag = answer.tag
    } catch (error) {
      // `sent`, not `doc`: after a reload, `doc` lacks what `base` now holds.
      pending ??= sent
      throw error
    }
  }

  /** Stops at a running timer: the person is still making changes. */
  async function drain() {
    while (pending && !timer) {
      const doc = pending
      pending = null
      try {
        await saveOnce(doc)
      } catch (error) {
        onError(error)
        return
      }
    }
  }

  // One save at a time: each needs the tag of the one before it.
  function start() {
    running ??= drain().finally(() => {
      running = null
    })
    return running
  }

  function stopTimer() {
    clearTimeout(timer)
    timer = undefined
  }

  return {
    change(doc) {
      pending = doc
      stopTimer()
      timer = setTimeout(() => {
        timer = undefined
        void start()
      }, delayMs)
    },
    async flush() {
      do {
        stopTimer()
        await start()
      } while (timer || running)
    },
  }
}

type Item = { id: string }

const isSame = <T extends Item>(one: T, other: T) =>
  (Object.keys(one) as (keyof T)[]).every((key) => one[key] === other[key])

function rebaseItems<T extends Item>(stored: T[], local: T[], base: T[]): T[] {
  const before = new Map(base.map((item) => [item.id, item]))
  const mine = new Map(local.map((item) => [item.id, item]))
  const storedIds = new Set(stored.map(({ id }) => id))
  const isNewOrEdited = (item: T) => {
    const old = before.get(item.id)
    return !old || !isSame(item, old)
  }
  // A removal wins only over an item the other side left as it was: an edit is a
  // person's words, and they must not vanish without a message.
  const kept = stored
    .filter((item) => mine.has(item.id) || isNewOrEdited(item))
    .map((item) => {
      const current = mine.get(item.id)
      return current && before.has(item.id) && isNewOrEdited(current)
        ? current
        : item
    })
  const added = local.filter(
    (item) => !storedIds.has(item.id) && isNewOrEdited(item)
  )
  return [...kept, ...added]
}

/** `stored` with what changed from `base` to `local` done to it. */
export function rebaseCanvas(
  stored: CanvasDoc,
  local: CanvasDoc,
  base: CanvasDoc
): CanvasDoc {
  return parseCanvas({
    version: 1,
    cards: rebaseItems(stored.cards, local.cards, base.cards),
    links: rebaseItems(stored.links, local.links, base.links),
  })
}

type Unsaved = { evalName: string; message: string }

function createUnsavedStore() {
  let unsaved: Unsaved | null = null
  const listeners = new Set<() => void>()
  function set(next: Unsaved | null) {
    unsaved = next
    listeners.forEach((listener) => listener())
  }
  return {
    get: () => unsaved,
    subscribe(listener: () => void) {
      listeners.add(listener)
      return () => void listeners.delete(listener)
    },
    failed(evalName: string, error: unknown) {
      const message = error instanceof Error ? error.message : String(error)
      set({ evalName, message })
    },
    saved(evalName: string) {
      if (unsaved?.evalName === evalName) set(null)
    },
    dismiss: () => set(null),
  }
}

/** Outside the hook: the app remounts a screen on an eval switch, so its state is gone. */
export const unsavedCanvas = createUnsavedStore()

type Session = { evalName: string; doc: CanvasDoc; saver: CanvasSaver }

type Held = {
  evalName: string
  doc: CanvasDoc
  error: unknown
  isRefused: boolean
}

export function useCanvasFile(evalName: string) {
  // No `refetchOnFocus`: after the first load the saver owns the document.
  const { data, error: loadError } = useApi(
    () => fetchCanvas(evalName),
    [evalName]
  )
  const loaded = useMemo(() => data && parseCanvas(data.doc), [data])
  const [held, setHeld] = useState<Held | null>(null)
  const unsaved = useSyncExternalStore(
    unsavedCanvas.subscribe,
    unsavedCanvas.get
  )
  const sessionRef = useRef<Session | null>(null)

  useEffect(() => {
    const flush = () => void sessionRef.current?.saver.flush()
    window.addEventListener("pagehide", flush)
    return () => {
      window.removeEventListener("pagehide", flush)
      flush()
      sessionRef.current = null
    }
  }, [evalName])

  function openSaver(base: CanvasDoc, tag: string): CanvasSaver {
    // A save that ends after the screen moved on must not touch the new document.
    const isShown = () => sessionRef.current?.saver === saver
    const update = (change: Partial<Held>) =>
      setHeld((previous) => previous && { ...previous, ...change })
    const saver: CanvasSaver = createCanvasSaver({
      save: async (next, ifMatch) => {
        const answer = await saveCanvas(evalName, next, ifMatch)
        if (!("conflict" in answer)) unsavedCanvas.saved(evalName)
        return answer
      },
      load: () => fetchCanvas(evalName),
      tag,
      base,
      rebase: rebaseCanvas,
      onReloaded: (doc) => {
        if (!isShown()) return
        sessionRef.current = { evalName, saver, doc }
        update({ doc })
      },
      onError: (error) => {
        if (!isShown()) {
          // Nothing retries this saver.
          console.error(`Changes to ${evalName} were not saved`, error)
          unsavedCanvas.failed(evalName, error)
          return
        }
        const isRefused = error instanceof ApiError && error.status === 403
        update(isRefused ? { error, isRefused } : { error })
      },
    })
    return saver
  }

  function change(next: CanvasDoc | ((doc: CanvasDoc) => CanvasDoc)) {
    const session =
      sessionRef.current?.evalName === evalName ? sessionRef.current : null
    // The ref, not `held`: two changes can come before the next render.
    const current = session?.doc ?? loaded
    if (!data || !current) return
    const doc = typeof next === "function" ? next(current) : next
    if (doc === current) return
    const saver = session?.saver ?? openSaver(current, data.tag)
    sessionRef.current = { evalName, saver, doc }
    setHeld((previous) => ({
      evalName,
      doc,
      error: null,
      isRefused: previous?.isRefused ?? false,
    }))
    // Sample data takes changes in memory only.
    if (!usesFixtures()) saver.change(doc)
  }

  const shown = held?.evalName === evalName ? held : null
  return {
    doc: shown?.doc ?? loaded,
    error: shown?.error ?? loadError,
    change,
    isReadOnly: usesFixtures() || (shown?.isRefused ?? false),
    /** The last eval left whose final save failed. */
    unsaved,
    dismissUnsaved: unsavedCanvas.dismiss,
  }
}
