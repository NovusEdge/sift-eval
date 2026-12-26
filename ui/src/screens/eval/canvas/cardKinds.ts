import {
  Bot,
  Database,
  FileCode,
  Flag,
  FolderGit2,
  Gavel,
  History,
  ListTodo,
  type LucideIcon,
  Quote,
  ShieldCheck,
  SlidersHorizontal,
  Split,
  StickyNote,
} from "lucide-react"

import type { CardKind } from "./canvasDoc"

/** A rough card's badge; a sticky has none. */
export const badgeOf = (kind: CardKind) =>
  kind === "instruction"
    ? undefined
    : kind === "branch"
      ? "Agent reshapes"
      : "Yours"

export const KIND_OF: Record<
  CardKind | "run" | "verdict",
  { label: string; icon: LucideIcon }
> = {
  task: { label: "Task", icon: ListTodo },
  config: { label: "Config", icon: SlidersHorizontal },
  run: { label: "Agent run", icon: Bot },
  check: { label: "Check", icon: ShieldCheck },
  judge: { label: "Judge", icon: Gavel },
  branch: { label: "Branch", icon: Split },
  verdict: { label: "Verdict", icon: Flag },
  verdict_rule: { label: "Verdict rule", icon: Flag },
  dataset: { label: "Dataset", icon: Database },
  files: { label: "Files", icon: FileCode },
  workspace: { label: "Workspace", icon: FolderGit2 },
  trial: { label: "Trial", icon: History },
  instruction: { label: "Instruction", icon: StickyNote },
  intent: { label: "Intent", icon: Quote },
}
