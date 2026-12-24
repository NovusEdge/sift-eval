import Sift.Spec

/-!
What the answers and verdicts mean: parts 1 to 3 on trajectories.

Nothing here can be run. A `Model` supplies what sift never sees: the
trajectories, which outcomes each one makes true, and on which trajectories an
observer's listed assumptions hold. The theorems say what a checked answer or
verdict then implies about the trajectory.
-/

namespace Sift

/-- The unseen side of an eval. -/
structure Model (T Rec : Type) where
  /-- The doc's `rec`: what a trial directory keeps of a trajectory. -/
  record : T → Rec
  /-- `φ_o`, by outcome name. -/
  holds : String → T → Prop
  /-- `K_{k,a}`, by observer name and answer: the trajectories on which the
  assumptions behind that answer are true. -/
  assumed : String → Bool → T → Prop

variable {T Rec : Type}

namespace Model

/-- Part 2's soundness of answer `a` of observer `k` about outcome `o`: on the
trajectories where its assumptions hold, the observer is never wrong when it
gives that answer. -/
def Sound (m : Model T Rec) (ans : Answers Rec) (o k : String) (a : Bool) : Prop :=
  ∀ τ, m.assumed k a τ → ans k (m.record τ) = .decided a → (m.holds o τ ↔ a = true)

/-- Every answer graded checked is sound. This is the claim the grade makes. -/
def CheckedSound (m : Model T Rec) (ans : Answers Rec) (S : Spec Rec) : Prop :=
  ∀ o ∈ S.outcomes, ∀ k ∈ o.observers, ∀ a, k.grade a = .checked → m.Sound ans o.name k.name a

/-- The combined answer for `o` on `τ`'s record has a ground that holds: some
confirmed observer gave a checked answer and that answer's assumptions are true
on `τ`. Several checked answers are alternatives, so one is enough. -/
def Rests (m : Model T Rec) (ans : Answers Rec) (o : OutcomeDecl) (τ : T) : Prop :=
  ∃ k ∈ o.observers, k.confirmed = true ∧
    ∃ a, ans k.name (m.record τ) = .decided a ∧ k.grade a = .checked ∧ m.assumed k.name a τ

/-- `τ ∈ Acc`: every wanted outcome holds and no forbidden one does. -/
def Acc (m : Model T Rec) (S : Spec Rec) (τ : T) : Prop :=
  ∀ o ∈ S.outcomes, ∀ kind, o.role.kind? = some kind → (m.holds o.name τ ↔ kind.goodAnswer = true)

/-- An observer that always says "cannot tell" is sound. -/
theorem sound_of_unknown (m : Model T Rec) {ans : Answers Rec} (o : String) {k : String}
    (a : Bool) (h : ∀ r, ans k r = .unknown) : m.Sound ans o k a := by
  intro τ _ hans
  rw [h] at hans
  cases hans

/-- The conflict flag is informative: when two sound observers of one outcome
disagree on a record, the assumptions of at least one are false there. -/
theorem conflict_informative (m : Model T Rec) {ans : Answers Rec} {o k₁ k₂ : String} {τ : T}
    (h₁ : m.Sound ans o k₁ true) (h₂ : m.Sound ans o k₂ false)
    (a₁ : ans k₁ (m.record τ) = .decided true) (a₂ : ans k₂ (m.record τ) = .decided false) :
    ¬(m.assumed k₁ true τ ∧ m.assumed k₂ false τ) := by
  rintro ⟨c₁, c₂⟩
  have t := (h₁ τ c₁ a₁).mpr rfl
  exact absurd ((h₂ τ c₂ a₂).mp t) (by decide)

/-- A checked answer among the votes comes from a confirmed observer. The mark
"unobserved" never gives one. -/
theorem mem_votes_checked {o : OutcomeDecl} {kind : Kind} {ans : Answers Rec} {r : Rec} {a : Bool}
    (h : (Answer.decided a, Grade.checked) ∈ o.votes kind ans r) :
    ∃ k ∈ o.observers, k.confirmed = true ∧ ans k.name r = .decided a ∧ k.grade a = .checked := by
  rcases List.mem_append.mp h with hmark | hobs
  · split at hmark <;> simp at hmark
  · obtain ⟨k, hk, hvote⟩ := List.mem_map.mp hobs
    obtain ⟨hk, hconf⟩ := List.mem_filter.mp hk
    refine ⟨k, hk, hconf, ?_⟩
    unfold ObserverDecl.vote at hvote
    split at hvote
    · rename_i a' ha'
      simp only [Prod.mk.injEq, Answer.decided.injEq] at hvote
      obtain ⟨rfl, hg⟩ := hvote
      exact ⟨ha', hg⟩
    · simp at hvote

/-- The conflict flag on an outcome means two confirmed observers gave opposite
checked answers, and on the trajectory behind the record the assumptions of at
least one of them are false. -/
theorem conflict_flag_informative (m : Model T Rec) {ans : Answers Rec} {S : Spec Rec}
    (hS : m.CheckedSound ans S) {o : OutcomeDecl} (ho : o ∈ S.outcomes) {kind : Kind} {τ : T}
    (hc : (combine (o.votes kind ans (m.record τ))).conflict = true) :
    ∃ k₁ ∈ o.observers, ∃ k₂ ∈ o.observers, k₁.confirmed = true ∧ k₂.confirmed = true ∧
      ans k₁.name (m.record τ) = .decided true ∧ ans k₂.name (m.record τ) = .decided false ∧
      ¬(m.assumed k₁.name true τ ∧ m.assumed k₂.name false τ) := by
  obtain ⟨ht, hf⟩ := Present.combine_conflict.mp hc
  have ht' := List.contains_iff_mem.mp ((present_has _ true .checked).symm.trans ht)
  have hf' := List.contains_iff_mem.mp ((present_has _ false .checked).symm.trans hf)
  obtain ⟨k₁, hk₁, hc₁, a₁, g₁⟩ := mem_votes_checked ht'
  obtain ⟨k₂, hk₂, hc₂, a₂, g₂⟩ := mem_votes_checked hf'
  exact ⟨k₁, hk₁, k₂, hk₂, hc₁, hc₂, a₁, a₂,
    m.conflict_informative (hS o ho k₁ hk₁ true g₁) (hS o ho k₂ hk₂ false g₂) a₁ a₂⟩

/-- A decided combined answer that rests on a true ground is right about the
trajectory. -/
theorem combined_answer_sound (m : Model T Rec) {ans : Answers Rec} {S : Spec Rec}
    (hS : m.CheckedSound ans S) {o : OutcomeDecl} (ho : o ∈ S.outcomes) {kind : Kind} {τ : T}
    {a : Bool} (hc : (combine (o.votes kind ans (m.record τ))).answer = .decided a)
    (hr : m.Rests ans o τ) : m.holds o.name τ ↔ a = true := by
  obtain ⟨k, hk, hconf, a', hans, hg, hK⟩ := hr
  have hmem : (Answer.decided a', Grade.checked) ∈ o.votes kind ans (m.record τ) := by
    refine List.mem_append_right _ (List.mem_map.mpr ⟨k, List.mem_filter.mpr ⟨hk, hconf⟩, ?_⟩)
    simp [ObserverDecl.vote, hans, hg]
  have hhas : (present (o.votes kind ans (m.record τ))).has a' .checked = true := by
    rw [present_has]
    exact List.contains_iff_mem.mpr hmem
  obtain rfl := Present.combine_answer_of_checked hhas hc
  exact hS o ho k hk a hg τ hK hans

theorem state_good {kind : Kind} {c : Combined} {g : Grade} (h : state kind c = .good g) :
    c.answer = .decided kind.goodAnswer := by
  unfold state at h
  split at h
  · split at h <;> simp_all
  · cases h

theorem state_bad {kind : Kind} {c : Combined} {g : Grade} (h : state kind c = .bad g) :
    c.answer = .decided (!kind.goodAnswer) := by
  unfold state at h
  split at h
  · rename_i a _ ha _
    split at h
    · cases h
    · rw [ha]
      cases a <;> cases kind <;> simp_all [Kind.goodAnswer]
  · cases h

/-- Every wanted or forbidden outcome contributes its state to the verdict. -/
theorem state_mem_states {S : Spec Rec} {ans : Answers Rec} {r : Rec} {o : OutcomeDecl}
    (ho : o ∈ S.outcomes) {kind : Kind} (hk : o.role.kind? = some kind) :
    state kind (combine (o.votes kind ans r)) ∈ S.states ans r := by
  refine List.mem_map.mpr ⟨(kind, combine (o.votes kind ans r)), ?_, rfl⟩
  exact List.mem_filterMap.mpr ⟨o, ho, by simp [OutcomeDecl.combined, hk]⟩

/-- Part 3: a checked pass means the trajectory is accepted, whenever the
answer for every wanted and forbidden outcome rests on a true ground. -/
theorem checked_pass_sound (m : Model T Rec) {ans : Answers Rec} {S : Spec Rec}
    (hS : m.CheckedSound ans S) {τ : T}
    (hv : verdict (S.states ans (m.record τ)) = (.pass, some .checked))
    (hr : ∀ o ∈ S.outcomes, o.role ≠ .watched → m.Rests ans o τ) : m.Acc S τ := by
  intro o ho kind hk
  have hgood := verdict_pass_checked hv _ (state_mem_states (ans := ans) (r := m.record τ) ho hk)
  refine m.combined_answer_sound hS ho (state_good hgood) (hr o ho ?_)
  intro hw
  rw [hw] at hk
  cases hk

/-- A fail graded checked has a bad answer graded checked behind it. -/
theorem checked_fail_has_bad {S : Spec Rec} {ans : Answers Rec} {r : Rec}
    (hv : verdict (S.states ans r) = (.fail, some .checked)) :
    ∃ o ∈ S.outcomes, ∃ kind, o.role.kind? = some kind ∧
      state kind (combine (o.votes kind ans r)) = .bad .checked := by
  obtain ⟨⟨kind, c⟩, hmem, hst⟩ := List.mem_map.mp (verdict_fail_grade hv).1
  obtain ⟨o, ho, hoc⟩ := List.mem_filterMap.mp hmem
  cases hk : o.role.kind? with
  | none => simp [OutcomeDecl.combined, hk] at hoc
  | some kind' =>
    simp only [OutcomeDecl.combined, hk, Option.map_some, Option.some.injEq, Prod.mk.injEq] at hoc
    obtain ⟨rfl, rfl⟩ := hoc
    exact ⟨o, ho, kind', hk, hst⟩

/-- Part 3: a checked fail means the trajectory is not accepted, whenever any
one bad answer rests on a true ground. -/
theorem checked_fail_sound (m : Model T Rec) {ans : Answers Rec} {S : Spec Rec}
    (hS : m.CheckedSound ans S) {τ : T} {o : OutcomeDecl} (ho : o ∈ S.outcomes) {kind : Kind}
    (hk : o.role.kind? = some kind) {g : Grade}
    (hbad : state kind (combine (o.votes kind ans (m.record τ))) = .bad g)
    (hr : m.Rests ans o τ) : ¬m.Acc S τ := by
  intro hacc
  have h₁ := m.combined_answer_sound hS ho (state_bad hbad) hr
  have h₂ := hacc o ho kind hk
  cases hgood : kind.goodAnswer <;> simp_all

/-- The two theorems above on the verdict itself: a fail graded checked means
the trajectory is not accepted, whenever the bad checked answers rest on true
grounds. One such answer is enough, and the verdict guarantees one exists. -/
theorem checked_fail_verdict_sound (m : Model T Rec) {ans : Answers Rec} {S : Spec Rec}
    (hS : m.CheckedSound ans S) {τ : T}
    (hv : verdict (S.states ans (m.record τ)) = (.fail, some .checked))
    (hr : ∀ o ∈ S.outcomes, ∀ kind, o.role.kind? = some kind →
      state kind (combine (o.votes kind ans (m.record τ))) = .bad .checked → m.Rests ans o τ) :
    ¬m.Acc S τ := by
  obtain ⟨o, ho, kind, hk, hbad⟩ := checked_fail_has_bad hv
  exact m.checked_fail_sound hS ho hk hbad (hr o ho kind hk hbad)

end Model

end Sift
