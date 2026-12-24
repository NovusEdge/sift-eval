/-!
The values of parts 2 and 3 of `docs/formalism.md`: an observer's answer, the
grade of an answer, and a verdict.
-/

namespace Sift

/-- What an observer says about one outcome on one record: `decided true` is ⊤
(it holds), `decided false` is ⊥ (it does not), `unknown` is "cannot tell". -/
inductive Answer where
  | decided (holds : Bool)
  | unknown
  deriving DecidableEq, Repr

/-- The grade of an answer, lowest first: unobserved < judged < checked. -/
inductive Grade where
  | unobserved
  | judged
  | checked
  deriving DecidableEq, Repr

namespace Grade

def rank : Grade → Nat
  | unobserved => 0
  | judged => 1
  | checked => 2

instance : LE Grade := ⟨fun g h => g.rank ≤ h.rank⟩

instance : DecidableRel (α := Grade) (· ≤ ·) := fun g h => Nat.decLe g.rank h.rank

end Grade

/-- The grade of an observer's answer. An observer is checked or judged; grade
unobserved comes only from the mark of part 3. -/
inductive ObserverGrade where
  | judged
  | checked
  deriving DecidableEq, Repr

def ObserverGrade.toGrade : ObserverGrade → Grade
  | judged => .judged
  | checked => .checked

inductive Verdict where
  | pass
  | fail
  | unknown
  deriving DecidableEq, Repr

end Sift
