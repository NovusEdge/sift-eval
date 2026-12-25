import {
  CircleQuestionMark,
  EyeOff,
  FileDiff,
  FlaskConical,
  FolderLock,
  type LucideIcon,
  Route,
  Scale,
  ShieldCheck,
  Terminal,
  TestTubes,
  TextQuote,
} from "lucide-react"

import { cn } from "@/lib/utils"

/** The types sift registers. A suite can add its own checkers, which get the fallback. */
const CHECK_TYPES = new Map<string, { Icon: LucideIcon; label: string }>([
  ["command", { Icon: Terminal, label: "command" }],
  ["test_truth", { Icon: FlaskConical, label: "tests" }],
  ["own_tests", { Icon: TestTubes, label: "own tests" }],
  ["diff_guard", { Icon: FileDiff, label: "diff guard" }],
  ["overlay_guard", { Icon: EyeOff, label: "overlay guard" }],
  ["eval_guard", { Icon: FolderLock, label: "eval guard" }],
  ["output", { Icon: TextQuote, label: "output" }],
  ["trajectory", { Icon: Route, label: "trajectory" }],
  ["decision_model", { Icon: Scale, label: "decision model" }],
  ["ael", { Icon: ShieldCheck, label: "ael" }],
])

export function CheckIcon({
  type,
  className,
}: {
  type: string
  className?: string
}) {
  const { Icon, label } = CHECK_TYPES.get(type) ?? {
    Icon: CircleQuestionMark,
    label: type,
  }
  const name = `${label} check`
  return (
    <span
      role="img"
      title={name}
      aria-label={name}
      className={cn("inline-flex shrink-0", className)}
    >
      <Icon className="size-4" aria-hidden />
    </span>
  )
}
