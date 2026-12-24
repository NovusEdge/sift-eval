# Formal model

Parts 2, 3 and 7 of [docs/formalism.md](../docs/formalism.md) in Lean 4: the combine rule, the verdict and the trusted checker as definitions that run, with the doc's claims about them proved. It uses core Lean only, with no Mathlib, and builds in under a minute.

Sift's Python does not implement these parts yet (see "Where sift differs today" in the doc), so nothing tests the Python against this model. `table.json` is kept for that test.

## Usage

```sh
cd formal
lake build                        # checks every proof and every #guard example
lake exe table | diff - table.json   # the committed table is current
```

The toolchain is pinned in `lean-toolchain`. CI runs both commands.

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
| The answer is the only answer at the highest grade | 2 | `Present.combine_answer_decided` |
| Checked answers that disagree give `?` with a conflict flag | 2, rule 4 | `Present.combine_conflict`, `Present.combine_conflict_unknown` |
| Disputed: a checked answer stands and a judge disagrees | 2, rule 2 | `Present.combine_disputed` |
| Judges that disagree give `?`; no majority vote | 2, rule 5 | `Present.combine_judged_disagree` |
| A conflict means a listed assumption is false | 2 | `Model.conflict_informative` |
| An observer that always says `?` is sound | 2 | `Model.sound_of_unknown` |
| One bad answer fails; a pass needs every answer | 3 | `verdict_fail_iff`, `verdict_pass_iff` |
| A fail has the highest grade among the bad answers | 3 | `verdict_fail_grade` |
| A pass has the lowest grade among all the answers | 3 | `verdict_pass_grade` |
| A checked pass means τ ∈ Acc when its assumptions hold | 3 | `Model.checked_pass_sound` |
| A checked fail means τ ∉ Acc when one bad answer's assumptions hold | 3 | `Model.checked_fail_has_bad`, `Model.checked_fail_sound` |
| passes ≤ accepted ≤ passes + undecided | 3 | `pass_rate_range` |
| An observer an agent adds can change no verdict and hide no failure | 7 | `safe_grade`, `safe_rule3` |
| It cannot end the loop | 7 | `safe_stop` |
| A safe change to a rule-abiding spec is accepted, never rejected | 7 | `safe_accept` |

The theorems depend on Lean's standard axioms only (`propext`, `Quot.sound`, `Classical.choice`).

`table.json` has one row for each of the 64 sets of (answer, grade) pairs the observers of an outcome can give, and one for each of the 128 sets of outcome states. `combine` and `verdict` read their input only through those sets (`present`, `verdict_congr`), so the rows cover every input.

## Choices

Lean needed an answer in these places where the doc gives none or can be read two ways. Each is a candidate edit to the doc.

1. **An outcome marked unobserved that also has observers.** The mark is modelled as one more answer: the good answer at grade unobserved. A confirmed observer's judged or checked answer therefore outranks it, and the mark decides only when every observer says `?`. An unobserved-grade observer that answers bad meets the mark at the same grade and gives `?`.
2. **Rule 3's "gets another".** Read as: a run whose verdict was in its allowed set under `S` gets a verdict outside that set under `S'`. A change from `fail` to `?` for a no-op is allowed. The allowed set is the one in `S`.
3. **Flags on watched outcomes.** "A conflict or disputed flag on any outcome is shown with the verdict" is modelled over the wanted and forbidden outcomes only.
4. **Where `safe` lets observers and outcomes be added.** At the end of an outcome's observer list and at the end of the outcome list. Order never changes a verdict (`combine_perm`, `verdict_perm`); the check is positional so that it stays a simple comparison. A change that also reorders waits for a person.
5. **Rule 5's "a confirmed observer in the spec".** Matched by name, on any outcome.
6. **The grade of an undecided verdict.** `g_V` is defined for pass and fail only; here an undecided verdict has no grade.
7. **No wanted or forbidden outcomes.** The verdict is a checked pass. The doc excludes the case by requiring a wanted outcome, and the soundness theorem holds for it trivially.
8. **Rule 1** (every verdict follows from its observers' answers) is true by construction: `Spec.grade` is the only way a verdict is computed.
9. **Disputed covers checked against judged only**, as in the doc. A checked or judged answer that outranks a disagreeing unobserved answer carries no mark.

## Limits

- `Sound.lean` takes soundness of checked answers as a hypothesis (`Model.CheckedSound`). Whether a real observer is sound under its listed assumptions is outside the model.
- Not modelled from parts 2, 3 and 7: `s_o(r)` (what a record settles), how often an observer answers, side effects, and the list of what is taken on trust.
- Parts 4, 5, 6 and 8 (spread, constraints, the stop rule's confidence bound, forecasts) are not formalized. The bounds in parts 5 and 8 need real numbers and finite sums, which means Mathlib.
