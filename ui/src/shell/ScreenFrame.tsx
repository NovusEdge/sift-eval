import { type ReactNode, useEffect, useRef, useState } from "react"

import { ComposerSlot } from "@/composer/Composer"
import { RequestBar } from "@/composer/RequestBar"
import { titlePrefix } from "@/lib/data/runProgress"
import { SCREEN_SCROLLER, useReturnToPlace } from "@/lib/returnPlace"

import { AgentLine } from "./AgentLine"
import { AgentPresence } from "./AgentPresence"
import { FilterBar } from "./FilterBar"
import { RunBars } from "./RunBar"
import { useRuns } from "./runs"

/** Both from `useApi`: an error means one thing with data and another without, so neither comes alone. */
type RequestResult =
  | { error: Error | null; data: unknown }
  | { error?: undefined; data?: undefined }

type ScreenStates = RequestResult & {
  /** The screen's skeleton while it loads, and nothing otherwise: `loading && <Skeleton />`. */
  loading?: ReactNode
  /** The sentence that says what is missing, or nothing when there is something to show. */
  empty?: string | false | null
  children?: ReactNode
}

export function ScreenFrame({
  title,
  showFilters = true,
  actions,
  titleAside,
  back,
  belowTitle,
  documentTitle = title,
  headingContext,
  hasRequestBar = true,
  ...states
}: ScreenStates & {
  title: string
  /**
   * Read before the title, such as "Trial of". A screen that passes it is one a person was
   * sent to, so its heading takes the focus and a screen reader says where they are.
   */
  headingContext?: string
  /** For the browser tab, where one screen has several addresses. */
  documentTitle?: string
  /** Controls of what the title names, beside it. */
  titleAside?: ReactNode
  /** A link to the screen this one belongs to, above the title. */
  back?: ReactNode
  /** Facts about what the title names, under it. */
  belowTitle?: ReactNode
  /** Off where no filter could change what is shown. */
  showFilters?: boolean
  /** The screen's own controls, at the right end of the title's row. */
  actions?: ReactNode
  /** Asks the agent for a change. Off where the screen puts a `ComposerDock` of its own. */
  hasRequestBar?: boolean
}) {
  const prefix = titlePrefix(useRuns().batches)
  useEffect(() => {
    document.title = `${prefix}${documentTitle} · sift`
  }, [prefix, documentTitle])

  const scroller = useRef<HTMLElement>(null)
  useReturnToPlace(scroller, !states.loading)
  const heading = useRef<HTMLHeadingElement>(null)
  const takesFocus = headingContext !== undefined
  useEffect(() => {
    if (takesFocus) heading.current?.focus({ preventScroll: true })
  }, [takesFocus])

  const frame = useRef<HTMLDivElement>(null)
  const [slot, setSlot] = useState<HTMLElement | null>(null)
  useEffect(() => {
    if (!slot) return
    const observer = new ResizeObserver(() =>
      frame.current?.style.setProperty("--bar", `${slot.offsetHeight}px`)
    )
    observer.observe(slot)
    return () => observer.disconnect()
  }, [slot])

  const screen = (
    // Without `relative`, absolutely positioned content below the fold, such as sr-only text,
    // is placed against the page and gives it a second scrollbar.
    <section
      ref={scroller}
      {...{ [SCREEN_SCROLLER]: true }}
      aria-label={title}
      // The bar lies over the end of the screen, so what is under it has to scroll clear.
      // No screen scrolls sideways. Left to `auto`, a fraction of a pixel too much at a
      // display scale such as 125% draws a bar that scrolls nothing, and that bar takes
      // the height that then brings a second one.
      className="relative flex h-svh flex-col overflow-x-hidden overflow-y-auto px-10 pt-7 pb-[max(--spacing(10),calc(var(--bar,0px)+--spacing(5)))]"
    >
      <header className="mb-6 flex flex-col gap-4">
        {back}
        <div className="flex min-h-9 flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 flex-wrap items-center gap-4">
            <h1
              ref={heading}
              tabIndex={takesFocus ? -1 : undefined}
              // No ring: the heading is no control, and a screen opened by its address
              // would show one around its title.
              className="text-2xl font-medium wrap-anywhere outline-none"
            >
              {takesFocus && <span className="sr-only">{headingContext} </span>}
              {title}
            </h1>
            {titleAside}
          </div>
          <div className="flex min-w-0 flex-wrap items-center gap-3">
            {actions}
            <AgentLine isCompact={Boolean(actions)} />
          </div>
        </div>
        {belowTitle}
        {showFilters && <FilterBar />}
        <RunBars />
      </header>
      <AgentPresence />
      <ScreenBody {...states} />
    </section>
  )

  return (
    <div ref={frame} className="relative">
      <ComposerSlot value={slot}>
        {screen}
        <div
          ref={setSlot}
          className="pointer-events-none absolute inset-x-0 bottom-0 z-20"
        />
        {hasRequestBar && <RequestBar />}
      </ComposerSlot>
    </div>
  )
}

/**
 * The content, or the state that stands in for it: an error without data wins over loading,
 * and loading over empty. An error with data is a failed refetch: the content stays, under a
 * line that says it is old. The messages centre themselves in a flex column parent.
 */
export function ScreenBody({ error, data, ...states }: ScreenStates) {
  if (error && data == null) {
    return <ScreenError title="Could not load this screen" error={error} />
  }
  return (
    <>
      {error && (
        <p role="alert" className="mb-4 shrink-0 text-sm">
          Could not refresh:{" "}
          <span className="font-mono break-words">{error.message}</span>. These
          are the last figures that loaded.
        </p>
      )}
      <LoadedBody {...states} />
    </>
  )
}

function LoadedBody({
  loading,
  empty,
  children,
}: Pick<ScreenStates, "loading" | "empty" | "children">) {
  if (loading) {
    return (
      <div role="status" aria-label="Loading">
        {loading}
      </div>
    )
  }
  if (empty) {
    return <p className="m-auto max-w-lg text-center text-muted">{empty}</p>
  }
  return children
}

/** Centres itself in a flex column parent. */
export function ScreenError({ title, error }: { title: string; error: Error }) {
  return (
    <div role="alert" className="m-auto max-w-lg text-center">
      <p>{title}</p>
      <p className="mt-2 font-mono text-sm text-muted">{error.message}</p>
    </div>
  )
}
