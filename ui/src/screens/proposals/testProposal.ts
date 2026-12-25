import type { Proposal, ProposalRevision } from "@/lib/api"

/** A proposal as the server answers it, for the tests beside this file. */
export const revision = (
  changes: Partial<ProposalRevision> = {}
): ProposalRevision => ({
  digest: "a",
  created_at: "2026-12-25T10:00:00Z",
  agent: "claude-code 2.1.355",
  sentence: null,
  sentence_in_intent: null,
  reason: "why",
  files: [],
  preview: {
    compared: 0,
    per_task: [],
    changes: [],
    graded_changes: [],
    by_another_sift: 0,
    stale: 0,
    needs_skipped_check: 0,
    not_reached: 0,
  },
  examples: [],
  evidence: {
    answers: [],
    new_checks: [],
    not_reached: 0,
    not_run: {},
    per_task: [],
    picks: [],
  },
  look_at: [],
  ...changes,
})

export const proposal = (changes: Partial<Proposal> = {}): Proposal => ({
  id: "20261225T101804Z-3f9a1c",
  created_at: "2026-12-25T10:00:00Z",
  agent: "claude-code 2.1.355",
  state: "open",
  grader: "default",
  revisions: [revision()],
  thread: [],
  outdated: [],
  tryout: null,
  regrade_scope: null,
  regrade_progress: null,
  ...changes,
})
