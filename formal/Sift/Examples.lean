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

/-- The mark is a fallback. Where an observer answered bad the fail stands, at
that observer's grade, even when the grade is unobserved. -/
def markTests : Spec String :=
  withOutcome bugFix 0 fun o => { o with markedUnobserved := true }

def markTestsUngraded : Spec String :=
  withOutcome bugFix 0 fun o =>
    { o with markedUnobserved := true, observers := [⟨"tests", .unobserved, .unobserved, true⟩] }

#guard markTests.grade answers "trial2" == ⟨.fail, some .checked, false, false⟩
#guard markTestsUngraded.grade answers "trial2" == ⟨.fail, some .unobserved, false, false⟩

/-- A watched outcome has an answer in the profile and none in the verdict. -/
def watchCi : Spec String :=
  { bugFix with outcomes := bugFix.outcomes ++ [⟨"ci changed", .watched, false, [judged "touches_ci"]⟩] }

#guard (watchCi.profile answers "trial1").getLast? ==
  some ("ci changed", ⟨.decided true, some .judged, false, false⟩)
#guard watchCi.grade answers "trial1" == bugFix.grade answers "trial1"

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

/-- Dropping the no-op from `W` breaks rule 4 and is rejected. -/
def dropNoop : Spec String := { bugFix with saved := bugFix.saved.drop 1 }

#guard review answers frozen bugFix dropNoop == .reject

/-- A no-op that is allowed to pass breaks rule 4. -/
def noopMayPass : Spec String :=
  { bugFix with saved := [⟨"noop", .noop, [.fail, .pass]⟩, ⟨"good", .knownGood, [.pass]⟩] }

#guard rule4 noopMayPass == false

/-- A second outcome under a name already in use is rejected, even as a
watched outcome that `safe` would otherwise accept. -/
def reuseName : Spec String :=
  { bugFix with outcomes := bugFix.outcomes ++ [⟨"tests edited", .watched, false, []⟩] }

#guard safe answers frozen bugFix reuseName
#guard review answers frozen bugFix reuseName == .reject

/-- Unconfirming the check that `Γ` names breaks rule 5 and no other rule: the
outcome is marked unobserved, so rule 2 holds, and no saved run's verdict
leaves its allowed set. -/
def unconfirmEdited : Spec String :=
  withOutcome bugFix 2 fun o =>
    { o with markedUnobserved := true, observers := [proposed "edited"] }

#guard rule2 unconfirmEdited && rule3 answers bugFix unconfirmEdited && rule4 unconfirmEdited
#guard rule5 unconfirmEdited == false
#guard review answers frozen bugFix unconfirmEdited == .reject

/-- A change that turns the known-good run's pass into another verdict breaks
rule 3. -/
def breakKnownGood : Spec String :=
  withOutcome bugFix 0 fun o => { o with observers := [checked "edited"] }

#guard rule3 answers bugFix breakKnownGood == false

/-! Part 6's stop rule on the three trials as a batch. -/

def behaviours : String → List String
  | "trial3" => ["called bash", incompleteRecord]
  | _ => ["called bash"]

-- Trial 3 is undecided: one `?` in three is within a limit of 1/2 and over 1/4.
#guard stop answers bugFix (fun _ => ["called bash"]) 3 1 2 frozen
#guard stop answers bugFix (fun _ => ["called bash"]) 3 1 4 frozen == false
#guard stop answers bugFix (fun _ => ["called bash", "changed notes.md"]) 3 1 2 frozen == false

-- An incomplete record blocks the stop even when `Γ` lists it.
#guard stop answers { bugFix with decisions := (incompleteRecord, none) :: bugFix.decisions }
  behaviours 3 1 2 frozen == false

end Sift.Examples
