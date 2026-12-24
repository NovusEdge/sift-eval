# Formal model

Parts 2, 3 and 7 of [docs/formalism.md](../docs/formalism.md) in Lean 4: the combine rule, the verdict and the trusted checker as definitions that run, with the doc's claims about them proved. It uses core Lean only, with no Mathlib, and a clean build takes about 20 seconds.

Sift's Python implements the combine rule, state and verdict in `src/sift_eval/verdict.py`, and `tests/test_verdict.py` checks it against every row of `table.json`. A grader file can declare outcomes, their kind and the unobserved mark, which `graded_verdict` in the same module reads as `Sift/Spec.lean` does; the `spec` rows of the table test that. Three observers list assumptions that sift tests on each record, which gives the checked grade. Not in the Python yet: assumptions about the setup, confirmed observers, and the checker of part 7.

## Usage

```sh
cd formal
lake build                        # checks every proof and every #guard example
lake exe table | diff - table.json   # the committed table is current
```

The toolchain is pinned in `lean-toolchain`. CI runs both commands when a file under `formal/` changes.

## Layout

| File | Contents |
|---|---|
| `Sift/Answer.lean` | Answers, grades, verdicts |
| `Sift/Combine.lean` | Part 2: combining the observers of one outcome |
| `Sift/Verdict.lean` | Part 3: the verdict, its grade, the pass-rate range |
| `Sift/Spec.lean` | An eval spec as data, and the verdict it gives a record |
| `Sift/Sound.lean` | Trajectories, assumptions, and what a checked verdict implies |
| `Sift/Checker.lean` | Part 7: `safe`, the rules, the checker's decision, part 6's stop rule |
| `Sift/Examples.lean` | The doc's worked examples, run as `#guard` checks |
| `Main.lean` | Prints `table.json` |

## Theorems

| Claim in the doc | Part | Lean name |
|---|---|---|
| The order of observers does not matter | 2 | `combine_perm` |
| A "cannot tell" answer changes nothing | 2, rule 1 | `combine_cons_unknown` |
| The grade is the highest grade present; agreement never raises it | 2, rule 3 | `Present.combine_grade_mem`, `Present.combine_grade_max` |
| Combining observers never gives grade unobserved | 2 | `Present.combine_grade_observed` |
| The answer is the only answer at the highest grade | 2 | `Present.combine_answer_decided` |
| Checked answers that disagree give `?` with a conflict flag | 2, rule 4 | `Present.combine_conflict`, `Present.combine_conflict_unknown` |
| Disputed: a checked answer stands and a judge disagrees | 2, rule 2 | `Present.combine_disputed` |
| Answers that disagree at the highest grade give `?`; no majority vote | 2, rules 4 and 5 | `Present.combine_disagree` |
| Two sound observers that disagree: an assumption of one is false | 2 | `Model.conflict_informative` |
| The conflict flag means two confirmed checked observers disagree and an assumption of one is false | 2 | `Model.conflict_flag_informative` |
| An observer that always says `?` is sound | 2 | `Model.sound_of_unknown` |
| The mark "unobserved" never changes an observer's answer or a flag | 3 | `OutcomeDecl.answer_of_decided`, `OutcomeDecl.answer_flags` |
| One bad answer fails; a pass needs every answer | 3 | `verdict_fail_iff`, `verdict_pass_iff` |
| A fail has the highest grade among the bad answers | 3 | `verdict_fail_grade` |
| A pass has the lowest grade among all the answers | 3 | `verdict_pass_grade` |
| A checked pass means τ ∈ Acc when its assumptions hold | 3 | `Model.checked_pass_sound` |
| A checked fail means τ ∉ Acc when a bad answer's assumptions hold | 3 | `Model.checked_fail_verdict_sound` (from `checked_fail_has_bad` and `checked_fail_sound`) |
| passes ≤ accepted ≤ passes + undecided | 3 | `pass_rate_range` |
| An observer an agent adds can change no verdict and hide no failure | 7 | `safe_grade`, `safe_rule3` |
| It cannot end the loop | 7 | `safe_stop` |
| A safe change to a rule-abiding spec is accepted, never rejected | 7 | `safe_accept` |

The theorems depend on Lean's standard axioms only (`propext`, `Quot.sound`, `Classical.choice`).

## Table

`table.json` has four lists:

| List | Rows | Function |
|---|---|---|
| `combine` | 16, one per set of (answer, grade) pairs the observers of an outcome can give | `Present.combine` |
| `state` | 14, one per kind of outcome and combined answer | `state` |
| `verdict` | 128, one per set of outcome states | `verdict` |
| `spec` | 166 specs with one record each | `Spec.grade`, `Spec.profile` |

`combine` and `verdict` read their input only through those sets (`present`, `verdict_congr`), so the rows cover every input. The `verdict` rows with a bad answer at grade unobserved cannot arise from a spec (`OutcomeDecl.answer_unobserved`); they are kept so that the list covers the whole function.

The `spec` rows cover how a spec turns into those inputs: the role of an outcome, the unobserved mark, and how the flags of several outcomes join. Each row gives every outcome's answer and the verdict.

- 102 rows have one outcome: each role, with and without the mark, over each of the 16 sets of answers its observers can give. Where no observer answers, the outcome appears once with no observer and once with an observer that cannot tell.
- 64 rows have two outcomes, every ordered pair from eight outcomes that differ in role, state and flags. They show which flags reach the verdict and that a watched outcome stays out of it.

The rows with two outcomes are chosen, not exhaustive. Every observer in a row is confirmed, since sift's Python has no unconfirmed observers; `Sift/Examples.lean` has cases for those. A row with no observer at all has a verdict in Lean, and `graded_verdict` returns nothing for it.

## Choices

Lean needed an answer in these places where the doc gave none or could be read two ways. The doc was edited on 2026-12-24 to say the same, except where a choice is marked "Lean only".

1. **An outcome marked unobserved that also has observers.** The mark is a fallback (`OutcomeDecl.markApplies`): it gives the outcome its good answer at grade unobserved only on a record where no confirmed observer gave a decided answer. Where an observer answered, the mark does nothing (`OutcomeDecl.answer_of_decided`), so it never weakens a bad answer.
2. **Observers are checked or judged.** Grade unobserved comes from the mark alone (`ObserverGrade`, `Present.combine_grade_observed`). An observer whose answer does not depend on the record would be the mark again or an outcome that always fails.
3. **Well-formed specs.** The doc required a wanted outcome and `ι ∩ F = ∅`, spoke of the observers of one outcome, and said "incomplete record" can never be in `Γ`, but no rule of part 7 tested any of it. `Spec.wellFormed`, the doc's new rule 6, does: a wanted outcome exists, outcome names and observer names are each unique, and `Γ` does not hold "incomplete record". The checker rejects a spec that fails it. Without unique names, two declarations of one outcome with opposite checked answers gave a checked fail with no conflict flag.
4. **Rule 3's "gets another".** Read as: a run whose verdict was in its allowed set under `S` gets a verdict outside that set under `S'`. A change from `fail` to `?` for a no-op is allowed. The run and its allowed set are the ones `S` holds, so a change that relabels a run and breaks a check together is rejected.
5. **Rule 4 and what a run may get.** A run tagged no-op must not have `pass` in its allowed set, and a known-good run may have only `pass`. The doc states both in part 6 and has no rule for them.
6. **Rule 5's "a confirmed observer in the spec".** A confirmed observer of a wanted or forbidden outcome, matched by name. A check that only feeds a watched outcome changes no verdict.
7. **Flags on watched outcomes.** Every named outcome has an answer with its own flags in the profile (`Spec.profile`). The verdict carries only the flags of the wanted and forbidden outcomes.
8. **Where `safe` lets observers and outcomes be added (Lean only).** At the end of an outcome's observer list and at the end of the outcome list. The doc identifies outcomes and observers by name and gives order no meaning, so this `safe` accepts fewer changes than the doc's: a change that also reorders waits for a person. Order never changes a verdict (`combine_perm`, `verdict_perm`).
9. **The grade of an undecided verdict.** `g_V` is defined for pass and fail only; here an undecided verdict has no grade.
10. **No wanted or forbidden outcomes.** `verdict` gives a checked pass. Choice 3 keeps such a spec from being accepted.
11. **Rule 1** (the checker computes every verdict itself) is true by construction: `Spec.grade` is the only way a verdict is computed, and no stored verdict is modelled.
12. **Disputed follows the doc's equation.** It covers a single checked answer against a judged one. When checked answers conflict and a judge also answers, the result has the conflict flag and no disputed mark.
13. **The stop rule's limit (Lean only).** `θ` is a fraction with a positive denominator; a zero denominator never stops. A batch size of 0 is allowed, as in the doc.
14. **Rules are tested on `S'` alone**, as the doc's `decide` says. A spec that breaks rule 2, 4, 5 or 6 rejects every change that does not repair it, so the first spec has to follow the rules already.

## Limits

- `Sound.lean` takes soundness of checked answers as a hypothesis (`Model.CheckedSound`). Whether a real observer is sound under its listed assumptions is outside the model.
- An assumption set (`Model.assumed`) is any predicate on trajectories. The doc's limits on what may be listed, such as "no assumption refers to the observer's own answer", are not modelled, so nothing here stops "my answer is right" from being an assumption.
- `pass_rate_range` is a counting statement over any verdict function that is right when it says pass or fail. Its link to `Acc` and the narrower range for checked verdicts are instances of it that are not stated separately.
- Not modelled from parts 2, 3, 6 and 7: `s_o(r)` (what a record settles), how often an observer answers, side effects, patterns in `Γ`, and the list of what is taken on trust.
- Parts 4, 5, 6 and 8 (spread, constraints, the stop rule's confidence bound, forecasts) are not formalized. The bounds in parts 5 and 8 need real numbers and finite sums, which means Mathlib.
