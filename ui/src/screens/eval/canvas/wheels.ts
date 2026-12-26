import {
  ArrowLeftRight,
  ClipboardPaste,
  Copy,
  Database,
  Gavel,
  LayoutGrid,
  ListTodo,
  Maximize2,
  MessageSquare,
  Pencil,
  Pin,
  Quote,
  ShieldCheck,
  Spline,
  Split,
  StickyNote,
  Tag,
  Trash2,
} from "lucide-react"

import type { RadialItem } from "@/components/ui/radial-menu"

import type { CardKind } from "./canvasDoc"

export type WheelAction =
  | { type: "add"; kind: CardKind }
  | { type: "paste" }
  | { type: "open" }
  | { type: "ask" }
  | { type: "link" }
  | { type: "copy" }
  | { type: "delete" }
  | { type: "instruction" }
  | { type: "edit" }
  | { type: "pin" }
  | { type: "label" }
  | { type: "reverse" }
  | { type: "tidy" }

export type WheelContext =
  | { on: "pane"; canPaste: boolean }
  | { on: "rough card"; cardId: string }
  /** `isFixed`: the run and verdict stages. */
  | { on: "stage"; stageId: string; isFixed: boolean }
  | { on: "sticky"; cardId: string }
  /** `isEvalOrder`: a line the canvas draws for the eval, which is not in the document. */
  | { on: "link"; linkId: string; isEvalOrder: boolean }
  | { on: "selection"; ids: string[] }

export type WheelItem = RadialItem & { action: WheelAction }

// Each list below is in WHEEL_SLOTS order.

function paneItems(canPaste: boolean): WheelItem[] {
  return [
    {
      slot: "N",
      label: "Task",
      sentence: "Task: a step the agent is asked to do",
      shortcut: "T",
      icon: ListTodo,
      action: { type: "add", kind: "task" },
    },
    {
      slot: "NE",
      label: "Check",
      sentence: "Check: a pass or fail test of the work",
      shortcut: "C",
      icon: ShieldCheck,
      action: { type: "add", kind: "check" },
    },
    {
      slot: "E",
      label: "Judge",
      sentence: "Judge: a model that grades the work",
      shortcut: "J",
      icon: Gavel,
      action: { type: "add", kind: "judge" },
    },
    {
      slot: "SE",
      label: "Branch",
      sentence: "Branch: a point where the eval splits",
      shortcut: "B",
      icon: Split,
      action: { type: "add", kind: "branch" },
    },
    {
      slot: "S",
      label: "Paste",
      sentence: "Paste: add the copied cards here",
      shortcut: "Ctrl+V",
      icon: ClipboardPaste,
      isDisabled: !canPaste,
      action: { type: "paste" },
    },
    {
      slot: "SW",
      label: "Data",
      sentence: "Data: a set of examples the eval uses",
      shortcut: "D",
      icon: Database,
      action: { type: "add", kind: "dataset" },
    },
    {
      slot: "W",
      label: "Instruction",
      sentence: "Instruction: a note that says what to do",
      shortcut: "I",
      icon: StickyNote,
      action: { type: "add", kind: "instruction" },
    },
    {
      slot: "NW",
      label: "Intent",
      sentence: "Intent: what a good result means to you",
      shortcut: "Q",
      icon: Quote,
      action: { type: "add", kind: "intent" },
    },
  ]
}

const open: WheelItem = {
  slot: "N",
  label: "Open",
  sentence: "Open: show all of this and edit it",
  shortcut: "Enter",
  icon: Maximize2,
  action: { type: "open" },
}

const ask = (subject: string): WheelItem => ({
  slot: "NE",
  label: "Ask",
  sentence: `Ask: put ${subject} in the prompt bar`,
  icon: MessageSquare,
  action: { type: "ask" },
})

const link: WheelItem = {
  slot: "E",
  label: "Link",
  sentence: "Link: draw a line from here to another",
  shortcut: "L",
  icon: Spline,
  action: { type: "link" },
}

const copy = (subject: string): WheelItem => ({
  slot: "SE",
  label: "Copy",
  sentence: `Copy: copy ${subject} to paste later`,
  shortcut: "Ctrl+D",
  icon: Copy,
  action: { type: "copy" },
})

const remove = (effect: string): WheelItem => ({
  slot: "S",
  label: "Delete",
  sentence: `Delete: remove ${effect}`,
  shortcut: "Delete",
  icon: Trash2,
  isDestructive: true,
  action: { type: "delete" },
})

const instruction = (subject: string): WheelItem => ({
  slot: "W",
  label: "Instruction",
  sentence: `Instruction: add a note on ${subject}`,
  shortcut: "I",
  icon: StickyNote,
  action: { type: "instruction" },
})

const stickyItems: WheelItem[] = [
  {
    slot: "N",
    label: "Edit",
    sentence: "Edit: change the text of this note",
    shortcut: "Enter",
    icon: Pencil,
    action: { type: "edit" },
  },
  ask("this note"),
  {
    slot: "E",
    label: "Pin",
    sentence: "Pin: stick this note to a card",
    shortcut: "L",
    icon: Pin,
    action: { type: "pin" },
  },
  copy("this note"),
  remove("this note"),
]

function linkItems(isEvalOrder: boolean): WheelItem[] {
  return [
    {
      slot: "N",
      label: "Label",
      sentence: "Label: name what this link means",
      shortcut: "Enter",
      icon: Tag,
      isDisabled: isEvalOrder,
      action: { type: "label" },
    },
    {
      slot: "E",
      label: "Reverse",
      sentence: "Reverse: point this link the other way",
      icon: ArrowLeftRight,
      isDisabled: isEvalOrder,
      action: { type: "reverse" },
    },
    { ...remove("this link"), isDisabled: isEvalOrder },
    instruction("this link"),
  ]
}

const selectionItems: WheelItem[] = [
  {
    slot: "N",
    label: "Tidy",
    sentence: "Tidy: line up the selected cards",
    icon: LayoutGrid,
    action: { type: "tidy" },
  },
  ask("these cards"),
  copy("these cards"),
  remove("these cards and their links"),
  instruction("these cards"),
]

export function wheelFor(context: WheelContext): WheelItem[] {
  switch (context.on) {
    case "pane":
      return paneItems(context.canPaste)
    case "rough card":
      return [
        open,
        ask("this card"),
        link,
        copy("this card"),
        remove("this card and its links"),
        instruction("this card"),
      ]
    case "stage":
      return [
        open,
        ask("this stage"),
        { ...link, isDisabled: context.isFixed },
        instruction("this stage"),
      ]
    case "sticky":
      return stickyItems
    case "link":
      return linkItems(context.isEvalOrder)
    case "selection":
      return selectionItems
  }
}
