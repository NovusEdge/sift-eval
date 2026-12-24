import Sift.Spec

/-!
Prints the expected result of the combine rule and of the verdict for every
input, and of a spec for a chosen set of specs, as JSON. `table.json` is this
output, kept in the repository so that a test of sift's Python can read it
without Lean installed.
-/

open Sift

def bools : List Bool := [false, true]

def allPresent : List Present :=
  bools.flatMap fun tc => bools.flatMap fun fc => bools.flatMap fun tj => bools.map fun fj =>
    ⟨tc, fc, tj, fj⟩

def subsets {α : Type} : List α → List (List α)
  | [] => [[]]
  | x :: xs => subsets xs ++ (subsets xs).map (x :: ·)

def allStates : List OutcomeState :=
  [.good .checked, .good .judged, .good .unobserved,
   .bad .checked, .bad .judged, .bad .unobserved, .undecided]

def gradeName : Grade → String
  | .checked => "checked"
  | .judged => "judged"
  | .unobserved => "unobserved"

def answerName : Answer → String
  | .decided true => "top"
  | .decided false => "bot"
  | .unknown => "unknown"

def verdictName : Verdict → String
  | .pass => "pass"
  | .fail => "fail"
  | .unknown => "unknown"

def stateName : OutcomeState → String
  | .good g => s!"good:{gradeName g}"
  | .bad g => s!"bad:{gradeName g}"
  | .undecided => "undecided"

def quoted (s : String) : String := s!"\"{s}\""

def gradeJson : Option Grade → String
  | some g => quoted (gradeName g)
  | none => "null"

def array (items : List String) : String := "[" ++ ", ".intercalate items ++ "]"

/-- One vote for each (answer, grade) pair in `p`. -/
def Sift.Present.votes (p : Present) : List Vote :=
  [ObserverGrade.checked, .judged].flatMap fun g =>
    [true, false].filterMap fun a => if p.has a g then some (.decided a, g) else none

def voteName : Vote → String
  | (.unknown, _) => "unknown"
  | (a, g) => s!"{answerName a}:{gradeName g.toGrade}"

def combineRow (p : Present) : String :=
  let votes := p.votes.map (quoted ∘ voteName)
  let c := p.combine
  s!"\{\"votes\": {array votes}, \"answer\": {quoted (answerName c.answer)}, " ++
    s!"\"grade\": {gradeJson c.grade}, \"conflict\": {c.conflict}, \"disputed\": {c.disputed}}"

def verdictRow (states : List OutcomeState) : String :=
  let v := verdict states
  s!"\{\"states\": {array (states.map (quoted ∘ stateName))}, " ++
    s!"\"verdict\": {quoted (verdictName v.1)}, \"grade\": {gradeJson v.2}}"

/-- Every (answer, grade) an outcome's answer can have, grade unobserved from
the mark included. The flags do not enter `state`. -/
def allCombined : List Combined :=
  ⟨.unknown, none, false, false⟩ ::
    [true, false].flatMap fun a =>
      [Grade.checked, .judged, .unobserved].map fun g => ⟨.decided a, some g, false, false⟩

def stateRow (kind : Kind) (c : Combined) : String :=
  let kindName := match kind with
    | .wanted => "wanted"
    | .forbidden => "forbidden"
  s!"\{\"kind\": {quoted kindName}, \"answer\": {quoted (answerName c.answer)}, " ++
    s!"\"grade\": {gradeJson c.grade}, \"state\": {quoted (stateName (state kind c))}}"

/-- An outcome of a spec case, with one confirmed observer per vote. Each
observer answers its vote on the case's one record. -/
structure CaseOutcome where
  name : String
  role : Role
  marked : Bool
  votes : List Vote

def CaseOutcome.observers (o : CaseOutcome) : List (String × Vote) :=
  (List.range o.votes.length).zip o.votes |>.map fun (i, v) => (s!"{o.name}.k{i + 1}", v)

def CaseOutcome.decl (o : CaseOutcome) : OutcomeDecl where
  name := o.name
  role := o.role
  markedUnobserved := o.marked
  observers := o.observers.map fun (name, v) => ⟨name, v.2, v.2, true⟩

def caseSpec (outcomes : List CaseOutcome) : Spec Unit := ⟨outcomes.map (·.decl), [], []⟩

def caseAnswers (outcomes : List CaseOutcome) : Answers Unit := fun name _ =>
  ((outcomes.flatMap (·.observers)).lookup name).elim .unknown (·.1)

def roleName : Role → String
  | .wanted => "wanted"
  | .forbidden => "forbidden"
  | .watched => "watched"

def specRow (outcomes : List CaseOutcome) : String :=
  let spec := caseSpec outcomes
  let answers := caseAnswers outcomes
  let outcomeJson := fun (o : CaseOutcome) (c : Combined) =>
    s!"\{\"name\": {quoted o.name}, \"kind\": {quoted (roleName o.role)}, " ++
      s!"\"unobserved\": {o.marked}, \"votes\": {array (o.votes.map (quoted ∘ voteName))}, " ++
      s!"\"answer\": {quoted (answerName c.answer)}, \"grade\": {gradeJson c.grade}, " ++
      s!"\"conflict\": {c.conflict}, \"disputed\": {c.disputed}}"
  let graded := spec.grade answers ()
  s!"\{\"outcomes\": {array (outcomes.zipWith outcomeJson ((spec.profile answers ()).map (·.2)))}, " ++
    s!"\"verdict\": {quoted (verdictName graded.verdict)}, \"grade\": {gradeJson graded.grade}, " ++
    s!"\"conflict\": {graded.conflict}, \"disputed\": {graded.disputed}}"

def allRoles : List Role := [.wanted, .forbidden, .watched]

/-- Every spec with one outcome: each role, with and without the mark, over
each set of (answer, grade) pairs its observers can give. Where no observer
answers, the outcome appears with no observer and with one that cannot tell. -/
def singleOutcomeCases : List (List CaseOutcome) :=
  allRoles.flatMap fun role => bools.flatMap fun marked => allPresent.flatMap fun p =>
    let withVotes := fun votes => [({ name := "a", role, marked, votes } : CaseOutcome)]
    if p.votes.isEmpty then [withVotes [], withVotes [(.unknown, .judged)]] else [withVotes p.votes]

/-- Outcomes whose flags and states differ, for the cases with two outcomes:
those show which flags reach the verdict and that a watched outcome does not
enter it. -/
def pairMembers (name : String) : List CaseOutcome :=
  [ { name, role := .wanted, marked := false, votes := [(.decided true, .checked), (.decided false, .checked)] },
    { name, role := .wanted, marked := false, votes := [(.decided true, .checked), (.decided false, .judged)] },
    { name, role := .wanted, marked := false, votes := [(.decided false, .judged)] },
    { name, role := .wanted, marked := true, votes := [] },
    { name, role := .forbidden, marked := false, votes := [(.decided true, .checked)] },
    { name, role := .forbidden, marked := false, votes := [(.unknown, .judged)] },
    { name, role := .watched, marked := false, votes := [(.decided true, .checked), (.decided false, .checked)] },
    { name, role := .watched, marked := false, votes := [(.decided false, .checked), (.decided true, .judged)] } ]

def pairCases : List (List CaseOutcome) :=
  (pairMembers "a").flatMap fun first => (pairMembers "b").map fun second => [first, second]

def rows (items : List String) : String := "[\n    " ++ ",\n    ".intercalate items ++ "\n  ]"

def main : IO Unit :=
  IO.println <|
    "{\n  \"combine\": " ++ rows (allPresent.map combineRow) ++
    ",\n  \"state\": " ++
      rows ([Kind.wanted, .forbidden].flatMap fun k => allCombined.map (stateRow k)) ++
    ",\n  \"verdict\": " ++ rows ((subsets allStates).map verdictRow) ++
    ",\n  \"spec\": " ++ rows ((singleOutcomeCases ++ pairCases).map specRow) ++ "\n}"
