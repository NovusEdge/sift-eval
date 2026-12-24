import Sift.Verdict

/-!
An eval spec as data (part 6's `S`), and the verdict it gives a record.

Observers are named, and what an observer program answers on a record comes
from outside the spec as `Answers`. The spec itself holds no functions, so two
specs can be compared, which the checker of part 7 needs.
-/

namespace Sift

/-- What each observer program answers on each record, by observer name. -/
abbrev Answers (Rec : Type) := String → Rec → Answer

structure ObserverDecl where
  name : String
  /-- `g_{k,⊤}`, the grade of the answer "it holds". -/
  gradeTop : ObserverGrade
  /-- `g_{k,⊥}`, the grade of the answer "it does not hold". -/
  gradeBot : ObserverGrade
  /-- Part 7: only a confirmed observer counts in a combined answer. -/
  confirmed : Bool
  deriving DecidableEq, Repr

def ObserverDecl.grade (k : ObserverDecl) : Bool → ObserverGrade
  | true => k.gradeTop
  | false => k.gradeBot

/-- "Cannot tell" has no grade in the doc; the one given here is never read. -/
def ObserverDecl.vote {Rec : Type} (ans : Answers Rec) (r : Rec) (k : ObserverDecl) : Vote :=
  match ans k.name r with
  | .decided a => (.decided a, k.grade a)
  | .unknown => (.unknown, .judged)

/-- Where a named outcome sits in `N`: in `ι`, in `F`, or only watched. -/
inductive Role where
  | wanted
  | forbidden
  | watched
  deriving DecidableEq, Repr

def Role.kind? : Role → Option Kind
  | wanted => some .wanted
  | forbidden => some .forbidden
  | watched => none

structure OutcomeDecl where
  name : String
  role : Role
  /-- Part 3: the spec accepts this outcome without looking. -/
  markedUnobserved : Bool
  observers : List ObserverDecl
  deriving DecidableEq, Repr

/-- The answers that count for an outcome on a record: those of its confirmed
observers. -/
def OutcomeDecl.votes {Rec : Type} (o : OutcomeDecl) (ans : Answers Rec) (r : Rec) : List Vote :=
  (o.observers.filter (·.confirmed)).map (·.vote ans r)

/-- Whether the mark "unobserved" decides the outcome on this record, and for
which kind of outcome. It is a fallback: it applies to a wanted or forbidden
outcome only where no confirmed observer gave a decided answer. -/
def OutcomeDecl.markApplies {Rec : Type} (o : OutcomeDecl) (ans : Answers Rec) (r : Rec) :
    Option Kind :=
  if o.markedUnobserved && (combine (o.votes ans r)).grade.isNone then o.role.kind? else none

/-- `v_o(r)` for a named outcome: the combined answer of its confirmed
observers, or its good answer at grade unobserved where the mark applies. -/
def OutcomeDecl.answer {Rec : Type} (o : OutcomeDecl) (ans : Answers Rec) (r : Rec) : Combined :=
  match o.markApplies ans r with
  | some kind => ⟨.decided kind.goodAnswer, some .unobserved, false, false⟩
  | none => combine (o.votes ans r)

/-- Where an observer answered, the mark does nothing, so it never changes a
bad answer. -/
theorem OutcomeDecl.answer_of_decided {Rec : Type} {o : OutcomeDecl} {ans : Answers Rec} {r : Rec}
    (h : (combine (o.votes ans r)).grade ≠ none) : o.answer ans r = combine (o.votes ans r) := by
  simp [OutcomeDecl.answer, OutcomeDecl.markApplies, h]

/-- Grade unobserved comes from the mark alone, so it is always on the good
answer. No outcome is bad at grade unobserved, and no verdict is a fail graded
unobserved. -/
theorem OutcomeDecl.answer_unobserved {Rec : Type} {o : OutcomeDecl} {ans : Answers Rec} {r : Rec}
    (h : (o.answer ans r).grade = some .unobserved) :
    ∃ kind, o.role.kind? = some kind ∧ (o.answer ans r).answer = .decided kind.goodAnswer := by
  unfold OutcomeDecl.answer at h ⊢
  split at h
  · rename_i kind happlies
    refine ⟨kind, ?_, rfl⟩
    unfold OutcomeDecl.markApplies at happlies
    split at happlies
    · exact happlies
    · cases happlies
  · exact absurd h (Present.combine_grade_observed _)

/-- The mark never raises or hides a flag. -/
theorem OutcomeDecl.answer_flags {Rec : Type} (o : OutcomeDecl) (ans : Answers Rec) (r : Rec) :
    (o.answer ans r).conflict = (combine (o.votes ans r)).conflict ∧
      (o.answer ans r).disputed = (combine (o.votes ans r)).disputed := by
  unfold OutcomeDecl.answer
  split
  · rename_i happlies
    unfold OutcomeDecl.markApplies at happlies
    split at happlies
    · rename_i hnone
      simp only [Bool.and_eq_true, Option.isNone_iff_eq_none] at hnone
      obtain ⟨hc, hd⟩ := Present.combine_flags_of_none hnone.2
      exact ⟨hc.symm, hd.symm⟩
    · cases happlies
  · exact ⟨rfl, rfl⟩

/-- The answer of a wanted or forbidden outcome with its kind; `none` for a
watched one, which no verdict reads. -/
def OutcomeDecl.combined {Rec : Type} (o : OutcomeDecl) (ans : Answers Rec) (r : Rec) :
    Option (Kind × Combined) :=
  o.role.kind?.map fun kind => (kind, o.answer ans r)

/-- What a saved run in `W` is claimed to be. Rule 4 of part 7 needs to find
the no-op and the known-good run. -/
inductive RunTag where
  | noop
  | knownGood
  | other
  deriving DecidableEq, Repr

/-- A run in `W`: a saved record with the set `V_w` of verdicts it may get. -/
structure SavedRun (Rec : Type) where
  record : Rec
  tag : RunTag
  allowed : List Verdict
  deriving DecidableEq, Repr

/-- The doc's `S = (N, ι, F, {obs_k}, Γ, W)`. `decisions` is `Γ`: each decided
behaviour with the name of the check that reads it, or `none` for ignored. -/
structure Spec (Rec : Type) where
  outcomes : List OutcomeDecl
  decisions : List (String × Option String)
  saved : List (SavedRun Rec)
  deriving DecidableEq, Repr

variable {Rec : Type}

def Spec.combined (S : Spec Rec) (ans : Answers Rec) (r : Rec) : List (Kind × Combined) :=
  S.outcomes.filterMap (·.combined ans r)

/-- Part 4's profile `π̂(r)`: the answer for every named outcome, watched ones
included, each with its own flags. -/
def Spec.profile (S : Spec Rec) (ans : Answers Rec) (r : Rec) : List (String × Combined) :=
  S.outcomes.map fun o => (o.name, o.answer ans r)

def Spec.states (S : Spec Rec) (ans : Answers Rec) (r : Rec) : List OutcomeState :=
  (S.combined ans r).map fun kc => state kc.1 kc.2

/-- A verdict with its grade and the flags shown with it: those of the wanted
and forbidden outcomes. A flag on a watched outcome stays in the profile. -/
structure Graded where
  verdict : Verdict
  grade : Option Grade
  conflict : Bool
  disputed : Bool
  deriving DecidableEq, Repr

def Spec.grade (S : Spec Rec) (ans : Answers Rec) (r : Rec) : Graded :=
  let v := verdict (S.states ans r)
  { verdict := v.1
    grade := v.2
    conflict := (S.combined ans r).any (·.2.conflict)
    disputed := (S.combined ans r).any (·.2.disputed) }

end Sift
