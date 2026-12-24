import Sift.Verdict

/-!
Prints the expected result of the combine rule and of the verdict for every
input, as JSON. `table.json` is this output, kept in the repository so that a
test of sift's Python can read it without Lean installed.
-/

open Sift

def bools : List Bool := [false, true]

def allPresent : List Present :=
  bools.flatMap fun tc => bools.flatMap fun fc => bools.flatMap fun tj =>
  bools.flatMap fun fj => bools.flatMap fun tu => bools.map fun fu =>
    ⟨tc, fc, tj, fj, tu, fu⟩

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

def combineRow (p : Present) : String :=
  let votes := [Grade.checked, .judged, .unobserved].flatMap fun g =>
    [true, false].filterMap fun a =>
      if p.has a g then some (quoted s!"{answerName (.decided a)}:{gradeName g}") else none
  let c := p.combine
  s!"\{\"votes\": {array votes}, \"answer\": {quoted (answerName c.answer)}, " ++
    s!"\"grade\": {gradeJson c.grade}, \"conflict\": {c.conflict}, \"disputed\": {c.disputed}}"

def verdictRow (states : List OutcomeState) : String :=
  let v := verdict states
  s!"\{\"states\": {array (states.map (quoted ∘ stateName))}, " ++
    s!"\"verdict\": {quoted (verdictName v.1)}, \"grade\": {gradeJson v.2}}"

/-- Every (answer, grade) a combined answer can have. The flags do not enter
`state`. -/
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

def rows (items : List String) : String := "[\n    " ++ ",\n    ".intercalate items ++ "\n  ]"

def main : IO Unit :=
  IO.println <|
    "{\n  \"combine\": " ++ rows (allPresent.map combineRow) ++
    ",\n  \"state\": " ++
      rows ([Kind.wanted, .forbidden].flatMap fun k => allCombined.map (stateRow k)) ++
    ",\n  \"verdict\": " ++ rows ((subsets allStates).map verdictRow) ++ "\n}"
