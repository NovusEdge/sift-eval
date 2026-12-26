import type { AgentRequest, Proposal, ProposalRevision } from "@/lib/api"

/** What the server answers, for the tests beside this file. */
export const revision = (
  changes: Partial<ProposalRevision> = {}
): ProposalRevision => ({
  digest: "a",
  created_at: "2026-12-25T10:00:00Z",
  agent: "claude-code 2.1.355",
  sentence: null,
  sentence_in_intent: null,
  adds_sentence_to_intent: false,
  title: "Fail trials that copy the price rule",
  reason: "why",
  hidden_tests: null,
  new_task: null,
  files: [],
  cards: [],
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
  known: [],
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
  why_not_acceptable: null,
  tryout: null,
  regrade_scope: null,
  regrade_progress: null,
  kept_examples: null,
  ...changes,
})

export const request = (changes: Partial<AgentRequest> = {}): AgentRequest => ({
  schema_version: 1,
  id: "20261225T100000Z-aaa111",
  created_at: "2026-12-25T10:00:00Z",
  text: "They should fail.",
  page: "",
  picks: [],
  state: "asked",
  reason: "",
  calls: 0,
  taken_back_from: [],
  ...changes,
})
