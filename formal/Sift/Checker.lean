import Sift.Spec

/-!
Part 7: the trusted checker sorts a proposed change from spec `S` to `S'` into
rejected, accepted, or waiting for a person. The theorems say that a change it
accepts on its own alters no verdict and cannot end the loop of part 6.
-/

namespace Sift

variable {Rec : Type}

/-- An observer the checker may add without a person: unconfirmed, graded
judged for both answers, and giving each answer on at least one of `runs`. -/
def addable (ans : Answers Rec) (runs : List Rec) (k : ObserverDecl) : Bool :=
  !k.confirmed && k.gradeTop == .judged && k.gradeBot == .judged &&
    runs.any (ans k.name · == .decided true) && runs.any (ans k.name · == .decided false)

/-- `o'` is `o` with addable observers appended and nothing else changed. -/
def outcomeExtends (ans : Answers Rec) (runs : List Rec) (o o' : OutcomeDecl) : Bool :=
  o'.name == o.name && o'.role == o.role && o'.markedUnobserved == o.markedUnobserved &&
    o'.observers == o.observers ++ o'.observers.drop o.observers.length &&
    (o'.observers.drop o.observers.length).all (addable ans runs)

/-- The new outcome list is the old one, each outcome extended, followed by
added watched outcomes whose observers are all addable. -/
def outcomesExtend (ans : Answers Rec) (runs : List Rec) :
    List OutcomeDecl → List OutcomeDecl → Bool
  | [], added =>
    added.all fun o =>
      o.role == .watched && !o.markedUnobserved && o.observers.all (addable ans runs)
  | _ :: _, [] => false
  | o :: os, o' :: os' => outcomeExtends ans runs o o' && outcomesExtend ans runs os os'

/-- The doc's `safe(S, S')`, over the frozen trials `D` and the runs in `W`. -/
def safe [DecidableEq Rec] (ans : Answers Rec) (frozen : List Rec) (S S' : Spec Rec) : Bool :=
  S'.decisions == S.decisions && S'.saved == S.saved &&
    outcomesExtend ans (frozen ++ S.saved.map (·.record)) S.outcomes S'.outcomes

/-- Rule 2: every wanted or forbidden outcome has a confirmed observer or is
marked unobserved. -/
def rule2 (S : Spec Rec) : Bool :=
  S.outcomes.all fun o =>
    o.role == .watched || o.markedUnobserved || o.observers.any (·.confirmed)

/-- A saved run gets a verdict it may get. -/
def SavedRun.ok (w : SavedRun Rec) (S : Spec Rec) (ans : Answers Rec) : Bool :=
  w.allowed.contains (S.grade ans w.record).verdict

/-- Rule 3: no run in `W` that got an allowed verdict under `S` gets a verdict
outside its allowed set under `S'`. -/
def rule3 (ans : Answers Rec) (S S' : Spec Rec) : Bool :=
  S.saved.all fun w => !w.ok S ans || w.ok S' ans

/-- Rule 4: `W` holds a no-op and a known-good run. Part 6 fixes what they may
get: a no-op must not pass, and a known-good run must pass. -/
def rule4 (S : Spec Rec) : Bool :=
  S.saved.any (·.tag == .noop) && S.saved.any (·.tag == .knownGood) &&
    S.saved.all fun w =>
      match w.tag with
      | .noop => !w.allowed.contains .pass
      | .knownGood => w.allowed.all (· == .pass)
      | .other => true

/-- Part 6's behaviour that can never be in `Γ`. -/
def incompleteRecord : String := "incomplete record"

/-- What the doc requires of a spec without a rule that tests it: at least one
wanted outcome, outcome names and observer names that are each unique, and no
decision on `incompleteRecord`.

With a repeated outcome name the observers of one outcome would be combined in
separate groups, and a name could be wanted and forbidden at once, against
`ι ∩ F = ∅`. An observer is "an observer of one outcome", so its name fixes the
outcome. -/
def Spec.wellFormed (S : Spec Rec) : Bool :=
  S.outcomes.any (·.role == .wanted) &&
    decide (S.outcomes.map (·.name)).Nodup &&
    decide (S.outcomes.flatMap (·.observers.map (·.name))).Nodup &&
    !S.decisions.any (·.1 == incompleteRecord)

def Spec.hasConfirmed (S : Spec Rec) (check : String) : Bool :=
  S.outcomes.any fun o =>
    o.role != .watched && o.observers.any fun k => k.name == check && k.confirmed

/-- Rule 5: every check that `Γ` names is a confirmed observer of a wanted or
forbidden outcome. A check that only feeds a watched outcome changes no
verdict, so the behaviour it reads would be ignored without being marked so. -/
def rule5 (S : Spec Rec) : Bool :=
  S.decisions.all fun d =>
    match d.2 with
    | none => true
    | some check => S.hasConfirmed check

/-- Rules 2 to 5 for a change from `S` to `S'`, and a well-formed `S'`. Rule 1, that every verdict
follows from its observers' answers by parts 2 and 3, holds by construction
here: `Spec.grade` is the only way a verdict is computed. -/
def followsRules (ans : Answers Rec) (S S' : Spec Rec) : Bool :=
  S'.wellFormed && rule2 S' && rule3 ans S S' && rule4 S' && rule5 S'

inductive Decision where
  | reject
  | accept
  | wait
  deriving DecidableEq, Repr

/-- The doc's `decide(S, S')`. -/
def review [DecidableEq Rec] (ans : Answers Rec) (frozen : List Rec) (S S' : Spec Rec) :
    Decision :=
  if !followsRules ans S S' then .reject
  else if safe ans frozen S S' then .accept
  else .wait

/-- Part 6's stop rule for a fresh batch, with the limit `θ` on the share of
undecided verdicts given as `limitNum / limitDen`. `behaviours` is `β`.

A batch that shows `incompleteRecord` never stops the loop, whatever
`decisions` holds. The last clause is not vacuous for a spec that follows
rule 4, which puts two runs in `W`. -/
def stop (ans : Answers Rec) (S : Spec Rec) (behaviours : Rec → List String) (n : Nat)
    (limitNum limitDen : Nat) (batch : List Rec) : Bool :=
  decide (n ≤ batch.length) &&
    batch.all (fun r =>
      (behaviours r).all fun b => b != incompleteRecord && S.decisions.any (·.1 == b)) &&
    decide (0 < limitDen) &&
    decide (batch.countP (fun r => (S.grade ans r).verdict == .unknown) * limitDen
      ≤ limitNum * batch.length) &&
    S.saved.all (·.ok S ans)

theorem addable_unconfirmed {ans : Answers Rec} {runs : List Rec} {k : ObserverDecl}
    (h : addable ans runs k = true) : k.confirmed = false := by
  simp [addable] at h
  exact h.1.1.1.1

/-- An extended outcome counts the same answers on every record, whatever the
observer programs answer. -/
theorem outcomeExtends_combined {ans : Answers Rec} {runs : List Rec} {o o' : OutcomeDecl}
    (h : outcomeExtends ans runs o o' = true) (ans' : Answers Rec) (r : Rec) :
    o'.combined ans' r = o.combined ans' r := by
  simp only [outcomeExtends, Bool.and_eq_true, beq_iff_eq, List.all_eq_true] at h
  obtain ⟨⟨⟨⟨_, hrole⟩, hmark⟩, hobs⟩, hadd⟩ := h
  have hfilter : o'.observers.filter (·.confirmed) = o.observers.filter (·.confirmed) := by
    rw [hobs, List.filter_append]
    have : (o'.observers.drop o.observers.length).filter (·.confirmed) = [] :=
      List.filter_eq_nil_iff.mpr fun k hk => by simp [addable_unconfirmed (hadd k hk)]
    simp [this]
  have hanswer : o'.answer ans' r = o.answer ans' r := by
    unfold OutcomeDecl.answer OutcomeDecl.markApplies OutcomeDecl.votes
    rw [hfilter, hmark, hrole]
  simp only [OutcomeDecl.combined, hanswer, hrole]

theorem outcomesExtend_combined {ans : Answers Rec} {runs : List Rec} :
    ∀ {os os' : List OutcomeDecl}, outcomesExtend ans runs os os' = true →
      ∀ (ans' : Answers Rec) (r : Rec),
        os'.filterMap (·.combined ans' r) = os.filterMap (·.combined ans' r)
  | [], added, h, ans', r => by
    simp only [outcomesExtend, List.all_eq_true, Bool.and_eq_true, beq_iff_eq] at h
    simp only [List.filterMap_nil, List.filterMap_eq_nil_iff]
    intro o ho
    simp [OutcomeDecl.combined, (h o ho).1.1, Role.kind?]
  | _ :: _, [], h, _, _ => by simp [outcomesExtend] at h
  | o :: os, o' :: os', h, ans', r => by
    simp only [outcomesExtend, Bool.and_eq_true] at h
    simp only [List.filterMap_cons, outcomeExtends_combined h.1 ans' r,
      outcomesExtend_combined h.2 ans' r]

/-- A change the checker accepts on its own alters no verdict, grade or flag,
on any record and for any observer programs. -/
theorem safe_grade [DecidableEq Rec] {ans : Answers Rec} {frozen : List Rec} {S S' : Spec Rec}
    (h : safe ans frozen S S' = true) (ans' : Answers Rec) (r : Rec) :
    S'.grade ans' r = S.grade ans' r := by
  simp only [safe, Bool.and_eq_true] at h
  have hc : S'.combined ans' r = S.combined ans' r := outcomesExtend_combined h.2 ans' r
  simp [Spec.grade, Spec.states, hc]

/-- A safe change keeps rule 3. -/
theorem safe_rule3 [DecidableEq Rec] {ans : Answers Rec} {frozen : List Rec} {S S' : Spec Rec}
    (h : safe ans frozen S S' = true) : rule3 ans S S' = true := by
  simp only [rule3, List.all_eq_true, SavedRun.ok, safe_grade h]
  intro w _
  cases w.allowed.contains (S.grade ans w.record).verdict <;> rfl

/-- A safe change cannot end the loop: the stop rule gives the same result. -/
theorem safe_stop [DecidableEq Rec] {ans : Answers Rec} {frozen : List Rec} {S S' : Spec Rec}
    (h : safe ans frozen S S' = true) (behaviours : Rec → List String) (n limitNum limitDen : Nat)
    (batch : List Rec) :
    stop ans S' behaviours n limitNum limitDen batch
      = stop ans S behaviours n limitNum limitDen batch := by
  have hg := safe_grade h ans
  simp only [safe, Bool.and_eq_true, beq_iff_eq] at h
  simp only [stop, SavedRun.ok, hg, h.1.1, h.1.2]

/-- What extending keeps of each old outcome, and where each new one comes from. -/
theorem outcomesExtend_mem {ans : Answers Rec} {runs : List Rec} :
    ∀ {os os' : List OutcomeDecl}, outcomesExtend ans runs os os' = true →
      (∀ o ∈ os, ∃ o' ∈ os', o'.role = o.role ∧ ∀ k ∈ o.observers, k ∈ o'.observers) ∧
      (∀ o' ∈ os', o'.role = .watched ∨
        ∃ o ∈ os, o'.role = o.role ∧ o'.markedUnobserved = o.markedUnobserved ∧
          ∀ k ∈ o.observers, k ∈ o'.observers)
  | [], added, h => by
    simp only [outcomesExtend, List.all_eq_true, Bool.and_eq_true, beq_iff_eq] at h
    exact ⟨fun _ ho => (nomatch ho), fun o' ho' => .inl (h o' ho').1.1⟩
  | _ :: _, [], h => by simp [outcomesExtend] at h
  | o :: os, o' :: os', h => by
    simp only [outcomesExtend, Bool.and_eq_true] at h
    obtain ⟨ih₁, ih₂⟩ := outcomesExtend_mem h.2
    have hext := h.1
    simp only [outcomeExtends, Bool.and_eq_true, beq_iff_eq] at hext
    obtain ⟨⟨⟨⟨_, hrole⟩, hmark⟩, hobs⟩, _⟩ := hext
    have hsub : ∀ k ∈ o.observers, k ∈ o'.observers := fun k hk => by
      rw [hobs]
      exact List.mem_append_left _ hk
    constructor
    · intro p hp
      rcases List.mem_cons.mp hp with rfl | hp
      · exact ⟨o', by simp, hrole, hsub⟩
      · obtain ⟨p', hp', hk⟩ := ih₁ p hp
        exact ⟨p', List.mem_cons_of_mem _ hp', hk⟩
    · intro p' hp'
      rcases List.mem_cons.mp hp' with rfl | hp'
      · exact .inr ⟨o, by simp, hrole, hmark, hsub⟩
      · rcases ih₂ p' hp' with hw | ⟨p, hp, hrest⟩
        · exact .inl hw
        · exact .inr ⟨p, List.mem_cons_of_mem _ hp, hrest⟩

/-- A safe change to a spec that follows the rules is never rejected: the
checker accepts it, unless an added outcome or observer reuses a name. -/
theorem safe_accept [DecidableEq Rec] {ans : Answers Rec} {frozen : List Rec} {S S' : Spec Rec}
    (h : safe ans frozen S S' = true) (h1 : S'.wellFormed = true)
    (h2 : rule2 S = true) (h4 : rule4 S = true) (h5 : rule5 S = true) :
    review ans frozen S S' = .accept := by
  have h3 := safe_rule3 h
  have hs := h
  simp only [safe, Bool.and_eq_true, beq_iff_eq] at hs
  obtain ⟨⟨hdec, hsaved⟩, hext⟩ := hs
  obtain ⟨hold, hnew⟩ := outcomesExtend_mem hext
  have h2' : rule2 S' = true := by
    simp only [rule2, List.all_eq_true, Bool.or_eq_true, beq_iff_eq, List.any_eq_true] at h2 ⊢
    intro o' ho'
    rcases hnew o' ho' with hw | ⟨o, ho, hrole, hmark, hsub⟩
    · exact .inl (.inl hw)
    · rcases h2 o ho with (hw | hm) | ⟨k, hk, hc⟩
      · exact .inl (.inl (hrole.trans hw))
      · exact .inl (.inr (hmark.trans hm))
      · exact .inr ⟨k, hsub k hk, hc⟩
  have h4' : rule4 S' = true := by simpa [rule4, hsaved] using h4
  have h5' : rule5 S' = true := by
    simp only [rule5, List.all_eq_true, hdec] at h5 ⊢
    intro d hd
    have := h5 d hd
    cases hd2 : d.2 with
    | none => rfl
    | some check =>
      simp only [hd2, Spec.hasConfirmed, List.any_eq_true, Bool.and_eq_true] at this ⊢
      obtain ⟨o, ho, hq, k, hk, hname⟩ := this
      obtain ⟨o', ho', hrole, hsub⟩ := hold o ho
      exact ⟨o', ho', hrole ▸ hq, k, hsub k hk, hname⟩
  simp [review, followsRules, h1, h2', h3, h4', h5', h]

end Sift
