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
  gradeTop : Grade
  /-- `g_{k,⊥}`, the grade of the answer "it does not hold". -/
  gradeBot : Grade
  /-- Part 7: only a confirmed observer counts in a combined answer. -/
  confirmed : Bool
  deriving DecidableEq, Repr

def ObserverDecl.grade (k : ObserverDecl) : Bool → Grade
  | true => k.gradeTop
  | false => k.gradeBot

def ObserverDecl.vote {Rec : Type} (ans : Answers Rec) (r : Rec) (k : ObserverDecl) : Vote :=
  match ans k.name r with
  | .decided a => (.decided a, k.grade a)
  | .unknown => (.unknown, .unobserved)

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

/-- The answers that count for an outcome on a record: the confirmed observers'
answers and, when the outcome is marked unobserved, the good answer at grade
unobserved. -/
def OutcomeDecl.votes {Rec : Type} (o : OutcomeDecl) (kind : Kind) (ans : Answers Rec) (r : Rec) :
    List Vote :=
  (if o.markedUnobserved then [(.decided kind.goodAnswer, .unobserved)] else []) ++
    (o.observers.filter (·.confirmed)).map (·.vote ans r)

/-- The combined answer of a wanted or forbidden outcome; `none` for a watched
one, which no verdict reads. -/
def OutcomeDecl.combined {Rec : Type} (o : OutcomeDecl) (ans : Answers Rec) (r : Rec) :
    Option (Kind × Combined) :=
  o.role.kind?.map fun kind => (kind, combine (o.votes kind ans r))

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

def Spec.states (S : Spec Rec) (ans : Answers Rec) (r : Rec) : List OutcomeState :=
  (S.combined ans r).map fun kc => state kc.1 kc.2

/-- A verdict with its grade and the flags shown with it. -/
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
