import { describe, expect, it } from "vitest"

import { ApiError, type EvalList } from "../api"
import { redirectFrom } from "./evalList"
import {
  createFailure,
  firstRunCommands,
  isFirstRun,
  nameProblem,
} from "./newEval"

describe("the first-run steps", () => {
  it("show only once the trial list has arrived empty", () => {
    expect(isFirstRun([])).toBe(true)
    expect(isFirstRun([{}])).toBe(false)
    expect(isFirstRun(undefined)).toBe(false)
  })
})

describe("a new eval's name", () => {
  const evals = [{ name: "Shop" }, { name: null }]

  it("is refused where the server refuses it", () => {
    for (const name of [
      "a b",
      "a/b",
      "..",
      "end.",
      "CON",
      "com1.txt",
      "shop",
    ]) {
      expect(nameProblem(name, evals), name).not.toBeNull()
    }
  })

  it("is left alone when it only resembles a refused one", () => {
    for (const name of ["", "console", "com10", "shop-2", "v1.2_b"]) {
      expect(nameProblem(name, evals), name).toBeNull()
    }
  })
})

describe("a refused create", () => {
  it("puts what the name can fix under the name", () => {
    const taken = new ApiError(409, "'x' is already used", "eval_exists")
    const bad = new ApiError(400, "A name has letters", "invalid_name")
    expect(createFailure(taken).field).toBe("name")
    expect(createFailure(bad)).toEqual({
      field: "name",
      text: "A name has letters",
    })
  })

  it("shows the server's reason for anything else", () => {
    const reason = "Could not create the eval: Permission denied"
    const failed = new ApiError(500, reason, "create_failed")
    expect(createFailure(failed)).toEqual({ field: "form", text: reason })
  })
})

it("runs a python eval by its script and quotes a path with a space", () => {
  const entry = { path: "/a b/x", guide_path: null, run_script_path: null }
  expect(firstRunCommands(entry)).toEqual({
    guide: "sift guide",
    run: "sift run '/a b/x' -g",
    report: "sift report '/a b/x'",
  })
  const python = { ...entry, run_script_path: "C:\\e\\run_eval.py" }
  expect(firstRunCommands(python).run).toBe("python C:\\e\\run_eval.py")
})

describe("an address without an eval", () => {
  const list = (names: string[], folders: string[] = []) =>
    ({
      evals: names.map((name) => ({ name })),
      new_eval_folders: folders,
    }) as EvalList

  it("goes into the only eval of a server that can create none", () => {
    expect(redirectFrom("/", list(["shop"]))).toBe("/e/shop")
  })

  it("keeps the home reachable where an eval can be created", () => {
    expect(redirectFrom("/", list(["shop"], ["/evals"]))).toBeNull()
    expect(redirectFrom("/", list([], ["/evals"]))).toBeNull()
    expect(redirectFrom("/failures", list(["shop"], ["/evals"]))).toBe(
      "/e/shop/failures"
    )
  })
})
