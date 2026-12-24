import Sift.Combine

/-!
Part 3: the combined answers for the wanted and forbidden outcomes become one
verdict with a grade, and verdicts over a batch bound the share of accepted
trials.
-/

namespace Sift

/-- Whether an outcome is in `ι` (wanted) or in `F` (forbidden). -/
inductive Kind where
  | wanted
  | forbidden
  deriving DecidableEq, Repr

/-- The doc's `good_o`: ⊤ for a wanted outcome, ⊥ for a forbidden one. -/
def Kind.goodAnswer : Kind → Bool
  | wanted => true
  | forbidden => false

/-- The doc's `c_o` (part 8), with the grade of the combined answer. -/
inductive OutcomeState where
  | good (g : Grade)
  | bad (g : Grade)
  | undecided
  deriving DecidableEq, Repr

def state (k : Kind) (c : Combined) : OutcomeState :=
  match c.answer, c.grade with
  | .decided a, some g => if a = k.goodAnswer then .good g else .bad g
  | _, _ => .undecided

/-- `V(r)` and `g_V(r)` from the states of the outcomes in `ι ∪ F`. The branches
are in priority order: a bad answer of the highest grade present decides a fail,
and among all-good answers the lowest grade present is the grade of the pass.

With no outcomes the result is a checked pass. The doc rules that case out by
requiring at least one wanted outcome. -/
def verdict (l : List OutcomeState) : Verdict × Option Grade :=
  if l.contains (.bad .checked) then (.fail, some .checked)
  else if l.contains (.bad .judged) then (.fail, some .judged)
  else if l.contains (.bad .unobserved) then (.fail, some .unobserved)
  else if l.contains .undecided then (.unknown, none)
  else if l.contains (.good .unobserved) then (.pass, some .unobserved)
  else if l.contains (.good .judged) then (.pass, some .judged)
  else (.pass, some .checked)

/-- The verdict depends only on which states are present, not on their order or
number. The table `Main.lean` prints, one row per set of states, is therefore
complete. -/
theorem verdict_congr {l l' : List OutcomeState} (h : ∀ s, s ∈ l ↔ s ∈ l') :
    verdict l = verdict l' := by
  simp [verdict, h]

theorem verdict_perm {l l' : List OutcomeState} (h : l.Perm l') : verdict l = verdict l' :=
  verdict_congr fun _ => h.mem_iff

/-- One bad answer is enough to fail. -/
theorem verdict_fail_iff {l : List OutcomeState} :
    (verdict l).1 = .fail ↔ ∃ g, .bad g ∈ l := by
  constructor
  · intro h
    simp only [verdict] at h
    repeat' split at h
    all_goals first
      | (refine ⟨.checked, ?_⟩; simp_all; done)
      | (refine ⟨.judged, ?_⟩; simp_all; done)
      | (refine ⟨.unobserved, ?_⟩; simp_all; done)
      | simp at h
  · rintro ⟨g, hg⟩
    cases g <;> simp only [verdict] <;> repeat' split
    all_goals simp_all

/-- A pass needs a good answer for every outcome. -/
theorem verdict_pass_iff {l : List OutcomeState} :
    (verdict l).1 = .pass ↔ ∀ s ∈ l, ∃ g, s = .good g := by
  constructor
  · intro h s hs
    simp only [verdict] at h
    repeat' split at h
    all_goals first | simp at h | skip
    all_goals
      cases s with
      | good g => exact ⟨g, rfl⟩
      | bad g => cases g <;> simp_all
      | undecided => simp_all
  · intro h
    have hb : ∀ g, OutcomeState.bad g ∉ l := fun g hg => by simpa using h _ hg
    have hu : OutcomeState.undecided ∉ l := fun hu => by simpa using h _ hu
    simp only [verdict]
    repeat' split
    all_goals simp_all

/-- The grade of a fail is the highest grade among the bad answers. -/
theorem verdict_fail_grade {l : List OutcomeState} {g : Grade} (h : verdict l = (.fail, some g)) :
    .bad g ∈ l ∧ ∀ g', .bad g' ∈ l → g' ≤ g := by
  simp only [verdict] at h
  repeat' split at h
  all_goals simp at h
  all_goals
    subst h
    refine ⟨by simp_all, fun g' hg' => ?_⟩
    cases g' <;> first | decide | simp_all

/-- The grade of a pass is the lowest grade among all the answers. -/
theorem verdict_pass_grade {l : List OutcomeState} {g : Grade} (h : verdict l = (.pass, some g)) :
    (∀ s ∈ l, ∃ g', s = .good g' ∧ g ≤ g') ∧ (l ≠ [] → .good g ∈ l) := by
  have hall := verdict_pass_iff.mp (by rw [h])
  simp only [verdict] at h
  repeat' split at h
  all_goals simp at h
  all_goals
    subst h
    refine ⟨fun s hs => ?_, fun hne => ?_⟩
    · obtain ⟨g', rfl⟩ := hall s hs
      refine ⟨g', rfl, ?_⟩
      cases g' <;> first | decide | simp_all
    · first
        | simp_all; done
        | cases l with
          | nil => exact absurd rfl hne
          | cons s _ =>
            obtain ⟨g', rfl⟩ := hall s (by simp)
            cases g' <;> simp_all

/-- A checked pass means every answer is good and checked. -/
theorem verdict_pass_checked {l : List OutcomeState} (h : verdict l = (.pass, some .checked)) :
    ∀ s ∈ l, s = .good .checked := by
  intro s hs
  obtain ⟨g', rfl, hg⟩ := (verdict_pass_grade h).1 s hs
  cases g' <;> first | rfl | exact absurd hg (by decide)

/-- Pass rates: when the pass and fail verdicts are correct, the number of
accepted trials lies between the passes and the passes plus the undecided.
Dividing by the number of trials gives the doc's range for `p`.

The narrower claim for checked verdicts is the same statement with every
judged or unobserved verdict turned into `unknown` first. -/
theorem pass_rate_range {α : Type} (accepted : α → Bool) (V : α → Verdict) (trials : List α)
    (hpass : ∀ x ∈ trials, V x = .pass → accepted x = true)
    (hfail : ∀ x ∈ trials, V x = .fail → accepted x = false) :
    trials.countP (V · = .pass) ≤ trials.countP accepted ∧
      trials.countP accepted ≤
        trials.countP (V · = .pass) + trials.countP (V · = .unknown) := by
  induction trials with
  | nil => simp
  | cons x xs ih =>
    have ih := ih (fun y hy => hpass y (by simp [hy])) (fun y hy => hfail y (by simp [hy]))
    have hp := hpass x (by simp)
    have hf := hfail x (by simp)
    simp only [List.countP_cons]
    cases hV : V x <;> cases ha : accepted x <;> simp_all <;> omega

end Sift
