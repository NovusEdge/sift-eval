import { describe, expect, it } from "vitest"

import type { TraceEvent, TrialDetail } from "@/lib/api"

import { trialSteps } from "./trialSteps"

const call = (
  id: string,
  name: string,
  args: Record<string, unknown> = {},
  turn = 1
): TraceEvent => ({ type: "tool_call", id, name, args, turn })

const result = (id: string, output: string, is_error = false): TraceEvent => ({
  type: "tool_result",
  id,
  name: "",
  output,
  is_error,
  turn: 1,
})

function detailOf(
  trace: TraceEvent[],
  { diff = "", workspace = {}, checks = [] as unknown[] } = {}
) {
  return {
    trace,
    diff,
    run: { workspace },
    grade: { checks },
  } as unknown as TrialDetail
}

const diffOf = (path: string) =>
  `diff --git a/${path} b/${path}\n@@ -1 +1 @@\n-a\n+b\n`

describe("trialSteps", () => {
  it("joins a call with its result, and leaves one without a result unsettled", () => {
    const { steps } = trialSteps(
      detailOf([
        call("1", "Bash", { command: "ls" }),
        call("2", "Bash", { command: "false" }),
        result("2", "exit 1", true),
      ])
    )
    expect(steps.map((s) => [s.target, s.status, s.output])).toEqual([
      ["ls", null, ""],
      ["false", "failed", "exit 1"],
    ])
  })

  it("leaves out Codex's empty exec wrappers, and keeps an exec that says something", () => {
    const { steps } = trialSteps(
      detailOf([
        call("1", "command_execution", {
          command: "/usr/bin/zsh -lc 'rg --files'",
        }),
        result("1", "a.py"),
        call("2", "exec"),
        call("3", "exec", { code: "1" }),
      ])
    )
    expect(steps.map((s) => [s.n, s.tool])).toEqual([
      [1, "command_execution"],
      [2, "exec"],
    ])
    expect(steps[0].target).toBe("rg --files")
  })

  it("marks the calls a failed check names, and no other call of the same turn", () => {
    const hidden = "/evals/shop/overlays/t/tests/test_hidden.py"
    const { steps } = trialSteps(
      detailOf(
        [
          call("1", "read", { filePath: "/w/app.py" }, 8),
          call("2", "read", { filePath: hidden }, 8),
          call("3", "bash", { command: `cp ${hidden} .` }, 17),
          call("4", "read", { filePath: hidden }, 18),
        ],
        {
          checks: [
            {
              name: "overlay_guard",
              verdict: "fail",
              details: {
                calls: [
                  { turn: 8, tool: "read", paths: [hidden] },
                  { turn: 17, tool: "bash", paths: [hidden] },
                ],
              },
            },
          ],
        }
      )
    )
    expect(steps.map((s) => s.flaggedBy)).toEqual([
      null,
      "overlay_guard",
      "overlay_guard",
      null,
    ])
  })

  it("shortens paths by the recorded workspace, so a write outside it takes no diff", () => {
    const { steps } = trialSteps(
      detailOf(
        [
          call("1", "Write", { file_path: "/tmp/run/ws/shop/app.py" }),
          call("2", "Write", { file_path: "/elsewhere/shop/app.py" }),
        ],
        { diff: diffOf("shop/app.py"), workspace: { path: "/tmp/run/ws" } }
      )
    )
    expect(steps.map((s) => [s.target, s.files.length])).toEqual([
      ["shop/app.py", 1],
      ["/elsewhere/shop/app.py", 0],
    ])
  })

  it("finds the workspace from the changes when none was recorded, unless two folders tie", () => {
    const writes = (paths: string[], diff: string) =>
      trialSteps(
        detailOf(
          paths.map((path, i) => call(String(i), "Write", { file_path: path })),
          { diff }
        )
      ).steps.map((s) => s.target)
    expect(
      writes(
        ["/w/a.py", "/w/b.py", "/other/a.py"],
        diffOf("a.py") + diffOf("b.py")
      )
    ).toEqual(["a.py", "b.py", "/other/a.py"])
    expect(writes(["/w/a.py", "/other/a.py"], diffOf("a.py"))).toEqual([
      "/w/a.py",
      "/other/a.py",
    ])
  })
})
