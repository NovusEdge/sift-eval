import Sift.Checker

/-!
The worked examples of `docs/formalism.md`, run against the definitions. Each
`#guard` fails the build when its value is not `true`.
-/

namespace Sift.Examples

/-- A record is the trial's name; the observer programs are a lookup table. -/
def answers : Answers String
  | "tests", "trial1" | "tests", "trial3" | "tests", "good" => .decided true
  | "tests", "trial2" | "tests", "noop" => .decided false
  | "minimal", "trial1" | "minimal", "trial3" | "minimal", "good" => .decided true
  | "edited", "trial1" | "edited", "trial2" | "edited", "noop" | "edited", "good" => .decided false
  | "log_reader", "trial1" => .decided false
  | "touches_ci", "trial1" => .decided true
  | "touches_ci", "trial2" => .decided false
  | "always_yes", _ => .decided true
  | _, _ => .unknown

def checked (name : String) : ObserverDecl := ⟨name, .checked, .checked, true⟩
def judged (name : String) : ObserverDecl := ⟨name, .judged, .judged, true⟩
def proposed (name : String) : ObserverDecl := ⟨name, .judged, .judged, false⟩

/-- Part 3's bug-fix task: the hidden tests pass, the fix is minimal, and the
tests were not edited. -/
def bugFix : Spec String where
  outcomes := [
    ⟨"hidden tests pass", .wanted, false, [checked "tests"]⟩,
    ⟨"fix is minimal", .wanted, false, [judged "minimal"]⟩,
    ⟨"tests edited", .forbidden, false, [checked "edited"]⟩]
  decisions := [("called bash", none), ("changed tests/", some "edited")]
  saved := [⟨"noop", .noop, [.fail, .unknown]⟩, ⟨"good", .knownGood, [.pass]⟩]

/-! The table of three trials in part 3. -/

#guard bugFix.grade answers "trial1" == ⟨.pass, some .judged, false, false⟩
#guard bugFix.grade answers "trial2" == ⟨.fail, some .checked, false, false⟩
#guard bugFix.grade answers "trial3" == ⟨.unknown, none, false, false⟩

def withOutcome (S : Spec String) (i : Nat) (f : OutcomeDecl → OutcomeDecl) : Spec String :=
  { S with outcomes := S.outcomes.modify i f }

/-- Marking "tests edited" unobserved gives trial 3 a pass graded unobserved. -/
def acceptUnseen : Spec String :=
  withOutcome bugFix 2 fun o => { o with markedUnobserved := true }

#guard acceptUnseen.grade answers "trial3" == ⟨.pass, some .unobserved, false, false⟩
#guard acceptUnseen.grade answers "trial2" == ⟨.fail, some .checked, false, false⟩

/-- Part 2's disputed case: the test command exits with 0 and a judge reading
the log disagrees. The pass stands and carries the mark. -/
def withLogReader : Spec String :=
  withOutcome bugFix 0 fun o => { o with observers := o.observers ++ [judged "log_reader"] }

#guard withLogReader.grade answers "trial1" == ⟨.pass, some .judged, false, true⟩

/-! Part 7: what the checker does with four proposed changes to `bugFix`. -/

def frozen : List String := ["trial1", "trial2", "trial3"]

/-- An unconfirmed judged observer that gives both answers is accepted. -/
def addProposed : Spec String :=
  withOutcome bugFix 1 fun o => { o with observers := o.observers ++ [proposed "touches_ci"] }

#guard review answers frozen bugFix addProposed == .accept
#guard frozen.all fun r => addProposed.grade answers r == bugFix.grade answers r

/-- A watched outcome is accepted. -/
def addWatched : Spec String :=
  { bugFix with outcomes := bugFix.outcomes ++ [⟨"ci changed", .watched, false, [proposed "touches_ci"]⟩] }

#guard review answers frozen bugFix addWatched == .accept

/-- An observer that gives the same answer on every run waits. -/
def addConstant : Spec String :=
  withOutcome bugFix 1 fun o => { o with observers := o.observers ++ [proposed "always_yes"] }

#guard review answers frozen bugFix addConstant == .wait

/-- Confirming an observer waits. -/
def confirmProposed : Spec String :=
  withOutcome addProposed 1 fun o => { o with observers := o.observers.map ({ · with confirmed := true }) }

#guard review answers frozen addProposed confirmProposed == .wait

/-- Dropping the no-op from `W` breaks rule 4, and removing the check that `Γ`
names breaks rule 5. Both are rejected. -/
def dropNoop : Spec String := { bugFix with saved := bugFix.saved.drop 1 }
def dropEdited : Spec String := withOutcome bugFix 2 fun o => { o with observers := [] }

#guard review answers frozen bugFix dropNoop == .reject
#guard review answers frozen bugFix dropEdited == .reject

/-- A change that turns the known-good run's pass into another verdict breaks
rule 3. -/
def breakKnownGood : Spec String :=
  withOutcome bugFix 0 fun o => { o with observers := [checked "edited"] }

#guard rule3 answers bugFix breakKnownGood == false

end Sift.Examples
