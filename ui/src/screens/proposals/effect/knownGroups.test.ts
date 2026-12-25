import { describe, expect, it } from "vitest"

import {
  type KnownEffect,
  knownGroups,
  notBrokenSentence,
  saidOf,
  trialsToKeep,
} from "./knownGroups"

const run = (
  name: string,
  effect: KnownEffect["effect"],
  suggested = false
): KnownEffect => ({
  task: "t1",
  name,
  why: "read it",
  effect,
  suggested,
  says: [],
})

describe("knownGroups", () => {
  it("keeps a break apart whose right answer nobody confirmed", () => {
    const groups = knownGroups([
      run("a", "breaks"),
      run("b", "breaks", true),
      run("c", "not_known"),
      run("d", "none"),
      run("e", "none", true),
    ])
    expect(groups.broken.map(({ name }) => name)).toEqual(["a"])
    expect(groups.brokenUnconfirmed.map(({ name }) => name)).toEqual(["b"])
    expect(groups.notKnown.map(({ name }) => name)).toEqual(["c"])
    expect(groups.notBroken).toBe(2)
  })
})

describe("trialsToKeep", () => {
  it("counts a trial once, and none whose answer is not settled", () => {
    const of = (
      trial_id: string,
      outcome: "right" | "wrong" | "not_known",
      dropped = false
    ) => ({ task: "t1", config_slug: "haiku", trial_id, outcome, dropped })
    expect(
      trialsToKeep([
        of("a", "right"),
        of("a", "right"),
        of("b", "right"),
        of("c", "wrong"),
        of("d", "not_known"),
        of("e", "right", true),
      ])
    ).toBe(2)
  })
})

describe("notBrokenSentence", () => {
  const sentence = (...known: KnownEffect[]) =>
    notBrokenSentence(knownGroups(known))

  it("claims nothing for the runs that are listed", () => {
    expect(sentence(run("a", "none"), run("b", "none"))).toBe(
      "It breaks none of the eval's 2 known runs."
    )
    expect(sentence(run("a", "none"), run("b", "not_known"))).toBe(
      "It does not break the other known run."
    )
    expect(sentence(run("a", "breaks"))).toBeNull()
  })
})

describe("saidOf", () => {
  it("makes a sentence of each thing the server says", () => {
    const says = ["check 'x' is gone, and it has to answer fail", "It broke."]
    expect(saidOf({ says })).toEqual([
      "Check 'x' is gone, and it has to answer fail.",
      "It broke.",
    ])
  })
})
