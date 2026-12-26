import { type ReactNode, useLayoutEffect, useRef, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { cn } from "@/lib/utils"

import type { CardKind } from "./canvasDoc"
import { KIND_OF } from "./cardKinds"

export function CanvasCard({
  kind,
  title,
  text,
  facts,
  result,
  badge,
  isRough,
  isSelected,
  isLoading,
  children,
}: {
  kind: CardKind | "run" | "verdict"
  title: string
  /** The person's words, clamped to four lines with a "more" toggle. */
  text?: string
  /** Real stages: one line of what the stage is, in mono. */
  facts?: string
  /** Real stages: one line of what the trials showed. */
  result?: { text: string; isAmber?: boolean } | null
  /** "Yours" on rough cards, "Agent reshapes" on a branch. */
  badge?: string
  isRough?: boolean
  isSelected?: boolean
  isLoading?: boolean
  children?: ReactNode
}) {
  const { label, icon: Icon } = KIND_OF[kind]
  return (
    <div
      className={cn(
        "flex w-58 flex-col gap-2 rounded-xl border border-line bg-surface p-4 text-sm",
        isRough && "border-dashed",
        isSelected && "ring-2 ring-text"
      )}
    >
      <div className="flex items-center gap-2">
        <span className="grid size-8 place-items-center rounded-lg bg-raised text-text [&_svg]:size-5">
          <Icon aria-hidden />
        </span>
        <span className="text-xs text-muted">{label}</span>
        {badge && (
          <span className="ml-auto rounded-full bg-raised px-2 text-xs text-text">
            {badge}
          </span>
        )}
      </div>
      {/* Not a heading: each node has its own name, and a canvas of headings is noise. */}
      {title && <p className="text-base wrap-anywhere text-text">{title}</p>}
      {text && <ClampedText text={text} />}
      {children}
      {facts && <p className="font-mono text-xs text-muted">{facts}</p>}
      {isLoading ? (
        <Skeleton shape="block" height={16} className="rounded" />
      ) : (
        result && (
          <p
            className={cn(
              "text-xs",
              result.isAmber ? "text-undecided" : "text-text"
            )}
          >
            {result.text}
          </p>
        )
      )}
    </div>
  )
}

function ClampedText({ text }: { text: string }) {
  const paragraph = useRef<HTMLParagraphElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [isCut, setIsCut] = useState(false)

  useLayoutEffect(() => {
    const element = paragraph.current
    // Open text overflows nothing, so measuring it would take away the "less" button.
    if (!element || isOpen) return
    setIsCut(element.scrollHeight > element.clientHeight)
  }, [text, isOpen])

  return (
    <div className="flex flex-col items-start gap-1">
      <p
        ref={paragraph}
        className={cn(
          "w-full wrap-anywhere whitespace-pre-line text-text",
          !isOpen && "line-clamp-4"
        )}
      >
        {text}
      </p>
      {isCut && (
        // Without `nodrag nopan` a press on it starts to drag the card.
        <button
          type="button"
          aria-expanded={isOpen}
          onClick={() => setIsOpen(!isOpen)}
          className="nodrag nopan cursor-pointer text-xs text-accent outline-ring focus-visible:outline-2"
        >
          {isOpen ? "less" : "more"}
        </button>
      )}
    </div>
  )
}
