import Sift.Answer

/-!
Part 2, "Combining observers of one outcome": every observer's answer on one
record becomes one answer with a grade and two flags.

The doc defines the result from the set `B_o(r)` of decided answers with their
grades. That set has at most four members, so it is modelled as four flags
(`Present`), and a list of observer answers is reduced to it by `present`.
-/

namespace Sift

/-- One observer's answer on a record, with the grade of that answer. -/
abbrev Vote := Answer × ObserverGrade

/-- The doc's `B_o(r)`: which decided answers are present at which grade. Field
`tc` is "some observer answered ⊤ at grade checked", `fj` is "⊥ at judged". -/
structure Present where
  tc : Bool
  fc : Bool
  tj : Bool
  fj : Bool
  deriving DecidableEq, Repr

/-- Whether answer `a` is present at grade `g`. -/
def Present.has (p : Present) : Bool → ObserverGrade → Bool
  | true, .checked => p.tc
  | false, .checked => p.fc
  | true, .judged => p.tj
  | false, .judged => p.fj

def present (l : List Vote) : Present where
  tc := l.contains (.decided true, .checked)
  fc := l.contains (.decided false, .checked)
  tj := l.contains (.decided true, .judged)
  fj := l.contains (.decided false, .judged)

theorem present_has (l : List Vote) (a : Bool) (g : ObserverGrade) :
    (present l).has a g = l.contains (.decided a, g) := by
  cases a <;> cases g <;> rfl

/-- The combined answer `v_o(r)` with its grade `g_o(r)` and flags. The grade is
`none` when every observer said "cannot tell". `combine` gives the grades
checked and judged only; grade unobserved enters with the mark of part 3
(`OutcomeDecl.answer`). -/
structure Combined where
  answer : Answer
  grade : Option Grade
  conflict : Bool
  disputed : Bool
  deriving DecidableEq, Repr

/-- `g_o(r)`: the highest grade among the answers other than "cannot tell". -/
def Present.topGrade (p : Present) : Option ObserverGrade :=
  if p.tc || p.fc then some .checked
  else if p.tj || p.fj then some .judged
  else none

def Present.combine (p : Present) : Combined :=
  match p.topGrade with
  | none => ⟨.unknown, none, false, false⟩
  | some g =>
    match p.has true g, p.has false g with
    | true, true => ⟨.unknown, some g.toGrade, g == .checked, false⟩
    | a, _ => ⟨.decided a, some g.toGrade, false, g == .checked && p.has (!a) .judged⟩

def combine (l : List Vote) : Combined :=
  (present l).combine

/-- The order of the observers does not matter. -/
theorem combine_perm {l l' : List Vote} (h : l.Perm l') : combine l = combine l' := by
  simp [combine, present, h.mem_iff]

/-- Rule 1: an observer that says "cannot tell" changes nothing. -/
theorem combine_cons_unknown (g : ObserverGrade) (l : List Vote) :
    combine ((.unknown, g) :: l) = combine l := by
  simp [combine, present]

/-- Splits on all 16 values of a `Present`. -/
local macro "all_cases" p:ident : tactic => `(tactic| (
  obtain ⟨tc, fc, tj, fj⟩ := $p
  cases tc <;> cases fc <;> cases tj <;> cases fj <;>
    simp_all [Present.combine, Present.topGrade, Present.has, ObserverGrade.toGrade]))

namespace Present

/-- The result has no grade exactly when no observer gave a decided answer. -/
theorem combine_grade_none {p : Present} :
    p.combine.grade = none ↔ ∀ a g, p.has a g = false := by
  constructor
  · intro h a g
    cases a <;> cases g <;> all_cases p
  · intro h
    have h1 := h true .checked; have h2 := h false .checked
    have h3 := h true .judged; have h4 := h false .judged
    clear h
    all_cases p

/-- A result with no grade has no flag. -/
theorem combine_flags_of_none {p : Present} (h : p.combine.grade = none) :
    p.combine.conflict = false ∧ p.combine.disputed = false := by
  all_cases p

/-- Combining observers never gives grade unobserved. -/
theorem combine_grade_observed (p : Present) : p.combine.grade ≠ some .unobserved := by
  all_cases p

/-- The grade of the result is the grade of some decided answer. -/
theorem combine_grade_mem {p : Present} {g : ObserverGrade}
    (h : p.combine.grade = some g.toGrade) : p.has true g = true ∨ p.has false g = true := by
  cases g <;> all_cases p

/-- No decided answer has a higher grade than the result. With `combine_grade_mem`
this is `g_o(r) = max`, and it is rule 3's "agreement never raises a grade". -/
theorem combine_grade_max {p : Present} {a : Bool} {g : ObserverGrade} (h : p.has a g = true) :
    ∃ g' : ObserverGrade, p.combine.grade = some g'.toGrade ∧ g.toGrade ≤ g'.toGrade := by
  cases a <;> cases g <;> all_cases p <;>
    first
      | exact ⟨.checked, rfl, by decide⟩
      | exact ⟨.judged, rfl, by decide⟩

/-- `v_o(r) = a` exactly when `a` is the only answer at the highest grade. -/
theorem combine_answer_decided {p : Present} {a : Bool} :
    p.combine.answer = .decided a ↔
      ∃ g : ObserverGrade,
        p.combine.grade = some g.toGrade ∧ p.has a g = true ∧ p.has (!a) g = false := by
  constructor
  · intro h
    cases a <;> all_cases p <;>
      first
        | (refine ⟨.checked, ?_⟩; simp; done)
        | (refine ⟨.judged, ?_⟩; simp; done)
  · rintro ⟨g, hg, h1, h2⟩
    cases a <;> cases g <;> all_cases p

/-- Rule 4: the conflict flag is set exactly when checked answers disagree. -/
theorem combine_conflict {p : Present} :
    p.combine.conflict = true ↔ p.tc = true ∧ p.fc = true := by
  all_cases p

theorem combine_conflict_unknown {p : Present} (h : p.combine.conflict = true) :
    p.combine.answer = .unknown := by
  all_cases p

/-- Rule 2: the disputed mark is set exactly when one checked answer stands and
a judged answer disagrees with it. -/
theorem combine_disputed {p : Present} :
    p.combine.disputed = true ↔
      ∃ a, p.combine.answer = .decided a ∧ p.combine.grade = some .checked ∧
        p.has (!a) .judged = true := by
  constructor
  · intro h
    all_cases p
  · rintro ⟨a, h1, h2, h3⟩
    cases a <;> all_cases p

/-- Rules 4 and 5: answers that disagree at the highest grade present give
"cannot tell", whether that grade is checked or judged. There is no majority
vote: `Present` does not even count the answers. -/
theorem combine_disagree {p : Present} {g : ObserverGrade}
    (hg : p.combine.grade = some g.toGrade)
    (ht : p.has true g = true) (hf : p.has false g = true) : p.combine.answer = .unknown := by
  cases g <;> all_cases p

/-- A checked answer fixes the grade of the result. -/
theorem combine_grade_of_checked {p : Present} {a : Bool} (h : p.has a .checked = true) :
    p.combine.grade = some .checked := by
  cases a <;> all_cases p

/-- A decided result agrees with every checked answer. -/
theorem combine_answer_of_checked {p : Present} {a b : Bool}
    (h : p.has a .checked = true) (hb : p.combine.answer = .decided b) : b = a := by
  cases a <;> cases b <;> all_cases p

end Present

end Sift
