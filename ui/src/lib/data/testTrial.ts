import type { TrialListItem } from "../api"

let created = 0

/** A passing trial with an id of its own; a test sets only the fields it is about. */
export function testTrial(fields: Partial<TrialListItem> = {}): TrialListItem {
  created += 1
  const config = fields.config_slug ?? "default"
  return {
    task: "task-a",
    config,
    config_slug: config,
    trial_id: `trial-${String(created).padStart(4, "0")}`,
    batch_id: "batch-1",
    batch_name: null,
    experiment: null,
    agent_id: "agent-1",
    status: "ok",
    verdict: "pass",
    reason: null,
    duration_ms: 1000,
    cost_usd: 0.1,
    started_at: "2026-12-01T10:00:00Z",
    human_annotations_count: 0,
    record_gaps: [],
    ...fields,
  }
}
