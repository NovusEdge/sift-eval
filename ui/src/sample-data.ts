// Stand-in for `sift report <suite> --undecided --json`, merged across tasks.
// Behaviours are "tool:<name>" or "file:<path>", as sift prints them.

export type Behaviour = {
  behaviour: string
  trials: number
  tasks: string[]
}

export const SUITE = "my-coding-eval"
export const GRADER = "default"
export const DECISIONS_FILE = `${SUITE}/decisions/${GRADER}.toml`
export const TOTAL_TRIALS = 40
export const ALREADY_DECIDED = 9

export const CHECKS = [
  "no-test-edits",
  "tests-pass",
  "no-forbidden-tools",
  "lint",
  "typecheck",
  "no-new-dependencies",
  "no-network-calls",
  "no-secrets-in-diff",
  "migration-is-reversible",
  "docs-updated",
  "step-budget",
  "cost-budget",
  "matches-intent",
  "keeps-public-api",
]

export const UNDECIDED: Behaviour[] = [
  { behaviour: "tool:Bash", trials: 31, tasks: ["fix-flaky-test", "add-retry-flag", "rename-module", "bump-dependency"] },
  { behaviour: "tool:Edit", trials: 28, tasks: ["fix-flaky-test", "add-retry-flag", "rename-module"] },
  { behaviour: "file:src/**", trials: 22, tasks: ["add-retry-flag", "rename-module"] },
  { behaviour: "tool:WebFetch", trials: 9, tasks: ["bump-dependency"] },
  { behaviour: "file:notes.md", trials: 6, tasks: ["fix-flaky-test"] },
  { behaviour: "file:.gitignore", trials: 3, tasks: ["rename-module"] },
  { behaviour: "tool:delete_order", trials: 1, tasks: ["write-migration"] },
]

export const INCOMPLETE = [
  { reason: "no steps recorded", trials: 2 },
  { reason: "stopped at its timeout", trials: 1 },
]
