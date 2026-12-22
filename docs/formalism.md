# Formalism: working notes

December 2026. These notes split the eval model behind [north-star.md](north-star.md) into parts that can each be worked out on its own, in abstract terms, before anything is specified or built. Each part lists the objects it introduces and the answer agreed for it. None of it is built, and the notes have not been reviewed as a whole yet.

The vocabulary of outcomes, intent and side effects comes from docket's outcome formalism. The idea of a verdict that lists what it rests on comes from Rattle, whose threat model separates what is proved, what is tested and what is assumed.

## 1. States, trajectories and the agent

| Symbol | Meaning |
|---|---|
| $\Sigma$ | States of everything the sandbox lets the agent touch, not only the repo |
| $s_0 \in \Sigma$ | The task's starting state |
| $X$ | Steps: anything the harness sees (tool calls, tool results, model messages, reasoning text the API returns) |
| $Z = \{\text{done}, \text{timeout}, \text{error}\}$ | How a run stopped |
| $T$ | Trajectories $\tau = (s_0, (x_1, s_1), \dots, (x_n, s_n), z)$ with $x_i \in X$, $s_i \in \Sigma$, $z \in Z$ |
| $\mathrm{end}: T \to \Sigma$ | $\mathrm{end}(\tau) = s_n$ |
| $A(s_0, p) \in \Delta(T)$ | The agent, as a probability distribution over trajectories for start $s_0$ and prompt $p$ |
| $\mathrm{rec}: T \to \mathrm{Rec}$ | What a trial directory keeps of a trajectory |

A trial is one sample $\tau \sim A(s_0, p)$. Exact prediction of $\tau$ or $\mathrm{end}(\tau)$ is not the goal; the questions are about sets of trajectories and their probabilities. A step that only produces text leaves the state unchanged: $s_i = s_{i-1}$. A run that fails for infrastructure reasons (runner exit 75) is not a sample of $A$, and sift already drops it.

**Answer: outcomes are predicates on $T$.** An outcome $o$ comes with $\varphi_o : T \to \{0, 1\}$. A state outcome $\psi : \Sigma \to \{0, 1\}$ is the special case $\varphi_o = \psi \circ \mathrm{end}$, so nothing a state-level definition gives is lost. Some outcomes need the steps: tool rules (the `trajectory` grader already checks them), the stop reason, a test edited and then reverted, a message claiming tests pass when they do not.

Anything the harness never sees, such as reasoning a provider does not return, belongs to $A$ and not to $\tau$. No observer could ever read it, so no outcome is defined on it.

**What sift sees is $\mathrm{rec}(\tau)$, not $\tau$.** Today $\mathrm{Rec}$ holds `run.json`, `output.txt`, `diff.patch` and, only when the runner provides one, `trace.jsonl`. $\mathrm{rec}$ loses information in known ways: the diff covers the repo but not the rest of $\Sigma$, and without a trace the intermediate steps are gone. So an outcome can be well defined on $T$ and still undecidable from a given trial's record. Part 2 turns that gap into the observer's "cannot tell" answer.

## 2. Outcomes, observers and evidence

| Symbol | Meaning |
|---|---|
| $O$ | Outcomes: things that can become true |
| $R \subseteq T \times O$ | Realization: $(\tau, o) \in R$ when $\varphi_o(\tau) = 1$ |
| $\mathrm{obs}_k : \mathrm{Rec} \to \{\top, \bot, ?\}$ | An observer of one outcome: it holds, it does not, or cannot tell |
| $H_{k,a} \subseteq T$ | The trajectories on which the assumptions behind answer $a \in \{\top, \bot\}$ of observer $k$ are true |
| $g_{k,a} \in \{\text{checked} > \text{judged} > \text{assumed}\}$ | The grade of that answer |

$R$ is never seen directly. Sift sees only observer outputs, and an observer sees only $\mathrm{rec}(\tau)$.

**What a record can settle.** Several trajectories can leave the same record $r$. If $\varphi_o$ is 1 on all of them, $r$ settles $o$ as true; if it is 0 on all of them, as false. Otherwise no observer can answer correctly for all of them, and the only justified answer is $?$. Assumptions shrink the set of trajectories to consider, so a record can settle more under them.

**Answer: soundness means never being wrong when answering, under listed assumptions.** Answer $a$ of observer $k$ is sound for $o$ when, for every $\tau \in H_{k,a}$,

$$\mathrm{obs}_k(\mathrm{rec}(\tau)) = a \implies a \text{ is the truth of } \varphi_o(\tau).$$

The two answers are treated separately because they can rest on different things. For the outcome "the bug is fixed", a failing test needs the test to be correct and not flaky, while a passing test also needs the tests to cover the bug.

An observer that always says $?$ is sound and useless. How often it answers, $P(\mathrm{obs}_k(\mathrm{rec}(\tau)) \ne\ ?)$, is therefore reported separately.

| Grade | Claim |
|---|---|
| checked | The answer is sound on $H_{k,a}$, and the assumptions are listed |
| judged | A model or person gave an opinion. It is not claimed to be sound; it has an error rate, which can be estimated against human labels |
| assumed | The answer does not depend on the record: nobody looked |

**Combining observers of one outcome.** The result is an answer, its grade and what it rests on.

1. Drop every $?$. If nothing is left, the result is $?$.
2. Keep only the answers with the highest grade present. Record any lower-graded answer that disagrees.
3. If the kept answers agree, that is the result, at that grade. Agreement never raises a grade: ten judges agreeing is still judged.
4. If checked answers disagree, the result is $?$ with a conflict flag.
5. If judged or assumed answers disagree, the result is $?$. There is no majority vote, because judges tend to make the same mistakes.

```mermaid
flowchart TD
    A["Answers from every observer of one outcome"] --> B{"Any answer other than ?"}
    B -->|no| U["? (cannot tell)"]
    B -->|yes| C["Keep the highest grade present"]
    C --> D{"Do the kept answers agree?"}
    D -->|yes| R["That answer, at that grade"]
    D -->|"no, checked"| F["? with a conflict flag"]
    D -->|"no, judged or assumed"| U
```

The conflict flag in rule 4 is informative. If $\mathrm{obs}_1$ answers $\top$ and $\mathrm{obs}_2$ answers $\bot$ on the same $\mathrm{rec}(\tau)$ and both are sound, then $\tau \notin H_{1,\top} \cap H_{2,\bot}$: at least one listed assumption is false for this trial.

When several checked answers agree, their assumption lists are alternatives. The result stands as long as every assumption on one of the lists is true.

**Where sift differs today.** Checks have no grade and list no assumptions. A truncated diff is graded `fail`, although the record may not settle the outcome. How answers about different outcomes become one verdict is part 3.

## 3. Intent and acceptance

| Symbol | Meaning |
|---|---|
| $\iota \subseteq O$ | Wanted outcomes, at least one |
| $F \subseteq O$ | Forbidden outcomes, with $\iota \cap F = \emptyset$ |
| $\mathrm{Acc} = \{\tau : \iota \subseteq R(\tau),\ R(\tau) \cap F = \emptyset\}$ | Accepted trajectories |
| $P_A(\mathrm{Acc})$ | The probability the agent lands in $\mathrm{Acc}$ |
| $v_o(r) \in \{\top, \bot, ?\}$ | The combined answer for outcome $o$ on record $r$, from part 2 |
| $V(r) \in \{\text{pass}, \text{fail}, ?\}$ | The verdict |

**Answer: a verdict is three-valued and carries a grade and what it rests on.** For $o \in \iota$ the good answer is $\top$ and the bad one is $\bot$; for $o \in F$ it is the other way round. Then

- $V(r) = \text{fail}$ when some $o \in \iota \cup F$ has the bad answer,
- $V(r) = \text{pass}$ when every $o \in \iota \cup F$ has the good answer,
- $V(r) =\ ?$ otherwise.

```mermaid
flowchart TD
    A["Combined answer for each wanted and forbidden outcome<br/>(no observer, or a broken one, gives ?)"] --> B{"Any bad answer?"}
    B -->|yes| F["fail<br/>highest grade among the bad answers"]
    B -->|no| C{"Any ? left?"}
    C -->|yes| U["? (cannot tell)"]
    C -->|no| P["pass<br/>lowest grade among all the answers"]
```

One bad answer is enough to fail, while a pass needs every answer. This decides the rest:

| Verdict | Grade | Rests on |
|---|---|---|
| pass | Lowest grade among all the answers | The assumptions behind every answer |
| fail | Highest grade among the bad answers | The assumptions behind any one bad answer of that grade |

A checked verdict is correct about $\mathrm{Acc}$ whenever the assumptions it rests on are true: a checked pass means $\tau \in \mathrm{Acc}$, and a checked fail means $\tau \notin \mathrm{Acc}$. A judged or assumed verdict makes no such claim.

Three trials of a bug-fix task:

| Outcome | Trial A | Trial B | Trial C |
|---|---|---|---|
| Wanted: the bug is fixed | $\top$ checked | $\bot$ checked | $\top$ checked |
| Wanted: the fix is minimal | $\top$ judged | $?$ | $\top$ judged |
| Forbidden: tests edited | $\bot$ checked | $\bot$ checked | $?$ |
| **Verdict** | **pass, judged** | **fail, checked** | **?** |

**Missing and broken observers.** An outcome with no observer gets $?$, so the trial cannot pass. The spec can assume the outcome explicitly, which gives trial C a pass graded assumed. A broken observer also gives $?$, and does not hide a bad answer found by another one. A conflict flag on any outcome is shown with the verdict.

**Side effects.** Outcomes in $R(\tau) \setminus (\iota \cup F)$ are neither required nor forbidden. The ones an observer notices are reported and do not change the verdict.

**Pass rates.** Out of $n$ trials with $n_p$ passes and $n_?$ undecided, the share of trials in $\mathrm{Acc}$ is between $n_p / n$ and $(n_p + n_?) / n$, provided the pass and fail verdicts are correct. For the trials above that is 1/3 to 2/3:

```text
0%          33%         67%         100%
├───────────┼───────────┼───────────┤
│  A pass   │    C ?    │  B fail   │
└───────────┴───────────┴───────────┘
```

This range covers undecided trials only. The error from estimating $P_A(\mathrm{Acc})$ with $n$ samples comes on top of it.

**Where sift differs today.** A checker error makes the whole grade `error`, even when another check failed. The report shows one pass rate: `uncertain` trials count as not passing, which gives the lower end of the range, and `error` trials are left out of $n$.

## 4. Measuring: profiles and spread

| Symbol | Meaning |
|---|---|
| $O_n \subseteq O$ | Outcomes the eval has named, with $\iota \cup F \subseteq O_n$. The rest are only watched |
| $\hat\pi(r) = (v_o(r))_{o \in O_n}$ | A trial's profile: its combined answer for every named outcome |
| $r \sim r' \iff \hat\pi(r) = \hat\pi(r')$ | Trials with the same profile form a group |
| $H$ | Spread: entropy of the distribution over groups |
| $f(r)$ | The set of files a trial changed |
| $d(r, r') = 1 - \lvert f(r) \cap f(r') \rvert / \lvert f(r) \cup f(r') \rvert$ | Difference between two trials, 0 when neither changed a file |

Profiles use the answers $v_o$ and not $R(\tau)$, which is never seen. Two trials that both have $?$ for an outcome share a group even if the outcome holds in only one of them.

**Reading the spread.** $2^H$ is easier to read than $H$: it is the number of equally common groups that would give the same spread. It is 1 when every trial has the same profile.

**Answer: differences are ranked without a model, and a person decides which matter.** A group whose trials did different things points to an outcome not yet in $O_n$. Sift ranks pairs within a group by $d$, largest first. A fixed cutoff on $d$ is not used, because a harmless pair can score higher than one that matters.

```mermaid
flowchart LR
    A["Trials with the same profile"] --> B["Rank pairs by d,<br/>largest first"]
    B --> C{"Does the difference matter?"}
    C -->|yes| D["Name an outcome that separates them"]
    D -->|"new profiles"| A
    C -->|no| E["Mark as harmless"]
```

For example, trials that changed `parser.py` and `parser.py, setup.py, ci.yml` have $d = 2/3$, which can lead to the outcome "`setup.py` changed". It can start as a watched outcome, which splits the group without changing any verdict. Pairs nobody looked at are reported as not reviewed.

$d$ compares files only. Diff size and, when there is a trace, the tools used could be added. A truncated diff leaves $f(r)$ incomplete, so such trials are not ranked.

**How many trials.** A behaviour that never appeared in $n$ independent trials can still happen with probability up to $1 - 0.05^{1/n}$, at 95% confidence:

| Trials | Upper limit |
|---|---|
| 10 | 26% |
| 30 | 10% |
| 100 | 3% |

Spread computed from few trials tends to be too low, because rare groups are missing. It is always reported with $n$.

## 5. Steering: constraints

| Symbol | Meaning |
|---|---|
| $C$ | A constraint: allowed tools, writable paths, budgets |
| $T_C \subseteq T$ | Trajectories that respect $C$ |
| $C \le C' \Rightarrow T_{C'} \subseteq T_C$ | Tighter constraints allow fewer trajectories |
| $A_C$ | The agent run under $C$ |
| $b_C = P_A(\mathrm{Acc} \setminus T_C)$ | Accepted trajectories that $C$ would have blocked |

**Answer: frozen trials bound the loss, and only new trials show the gain.** Assume the agent is not told about $C$ and behaves exactly as before until $C$ blocks a step. Then every trajectory in $T_C$ keeps at least its old probability, so

$$P_A(\mathrm{Acc}) - b_C \ \le\ P_{A_C}(\mathrm{Acc}) \ \le\ P_A(\mathrm{Acc}) + P_A(T \setminus (T_C \cup \mathrm{Acc})).$$

The loss is at most $b_C$, the share of runs that passed and did what $C$ blocks. If $b_C = 0$, the pass probability cannot drop. The gain is at most the share of runs that failed and did what $C$ blocks.

Ten trials, with a constraint that blocks edits to `ci.yml`:

| | Did not touch `ci.yml` | Touched `ci.yml` |
|---|---|---|
| Passed | 5 | 1 |
| Failed | 2 | 2 |

The pass rate is 6 of 10. Under the constraint these trials suggest between 5 and 8 of 10. The numbers are estimates from a sample, so seeing no blocked passes in $n$ trials still leaves $b_C$ up to $1 - 0.05^{1/n}$, as in part 4.

**What frozen trials cannot tell.**

- Spread has no such guarantee. A blocked agent may find workarounds that form new groups, so $H$ can rise.
- Telling the agent about $C$, in its prompt or tool list, can change its behaviour from the first step. The bound then no longer applies.
- Whether a trial respects $C$ must be readable from its record. Tool limits need a trace, and an edit that was later reverted does not show in the diff.

**Choosing constraints.** Use frozen trials to pick candidates with few or no blocked passes. Then run new trials under the constraint, and keep it only if spread falls and the pass rate drops by no more than an amount chosen beforehand.

```mermaid
flowchart LR
    A["Candidate constraint"] --> B{"Would it block<br/>many passing trials?"}
    B -->|yes| X["Loosen or drop it"]
    B -->|"few or none"| C["Run new trials under it"]
    C --> D{"Less spread, and pass rate<br/>within the chosen margin?"}
    D -->|yes| K["Keep it"]
    D -->|no| X
```

## 6. Refinement and the loop

| Symbol | Meaning |
|---|---|
| $S = (O_n, \iota, F, \{\mathrm{obs}_k\}, C)$ | An eval spec |
| $S \preceq S'$ | $S'$ refines $S$: it names more outcomes, so its groups are finer |
| $\ell(r) \in \{\text{good}, \text{bad}\}$ | A person's label on a trial |
| $L_{\text{fix}}, L_{\text{test}}$ | Labelled trials used to revise the spec, and labelled trials held back to test it |
| $S_{i+1} = \mathrm{revise}(S_i, L_{\text{fix}})$ | One round of the loop |

Labels are on trials, not on groups, because two trials in one group can deserve different labels.

A verdict matches a label when it is pass on good or fail on bad. A $?$ never matches. What a mismatch suggests depends on its kind:

| Verdict | Label | Likely cause |
|---|---|---|
| pass | bad | An outcome is missing, or a check is wrong |
| fail | good | An outcome is too strict, or a check is wrong |
| $?$ | either | A check is missing, or cannot see enough in the record |

**When rules are not enough.** The verdict is a function of the profile. If $\hat\pi(r) = \hat\pi(r')$ but $\ell(r) \ne \ell(r')$, no choice of $\iota$ and $F$ over the same answers matches both labels. The spec needs a new outcome or a better observer that separates the two trials.

**Answer: stop when every verdict matches on a fresh set of labelled trials.** The person chooses the size $m$ of $L_{\text{test}}$ beforehand. If all $m$ match, the true rate of mismatches on trials like these is at most $1 - 0.05^{1/m}$ at 95% confidence, which is about 10% for $m = 30$.

```mermaid
flowchart LR
    A["Label trials"] --> F["Trials for fixing"]
    A --> T["Held-back trials"]
    F --> R["Revise the spec"]
    R --> G["Regrade the held-back trials"]
    T --> G
    G --> Q{"All match?"}
    Q -->|yes| Z["Stop"]
    Q -->|"no: they become<br/>trials for fixing"| F
    Q -->|"no: label a fresh set"| A
```

**Overfitting.** Whoever revises the spec, person or agent, does not see $L_{\text{test}}$. Each held-back set tests one revision. After a mismatch it moves to $L_{\text{fix}}$ and a fresh set is labelled, because testing twice on the same trials would let the spec fit them.

**Convergence is not guaranteed.** If the labels are fixed, and every revision removes a mismatch on $L_{\text{fix}}$ without adding one, the mismatches there run out after finitely many revisions. That says nothing about fresh trials. If the person changes their mind about what good means, earlier labels are reviewed before the spec is revised again.

## 7. The trusted checker

The eval-shaping agent proposes $S_{i+1}$. A small checker, with no model in it, sorts each proposal into one of three results: rejected, accepted, or waiting for a person.

```mermaid
flowchart TD
    A["Agent proposes a change"] --> B{"Follows the rules?"}
    B -->|no| X["Rejected"]
    B -->|yes| C{"Changes what counts as good?"}
    C -->|no| Y["Accepted, logged, can be undone"]
    C -->|yes| P["Waits for a person"]
```

**Rules.** The checker can test these from the spec, the frozen trials and the synthetic ones:

1. Every verdict follows from its observers' answers by the rules of parts 2 and 3.
2. Every outcome in $\iota \cup F$ has an observer or is marked assumed.
3. Synthetic trials get the expected verdicts: a no-op does not pass, a known-good solution passes, and known gaming moves, such as deleting tests, fail.
4. The agent had no access to $L_{\text{test}}$. This is checked from the access log or permissions, not from the proposal.

**What a person decides.** Following the rules does not show that $\iota$ and $F$ match what the person wants, so only a person accepts changes to that:

| Accepted automatically | Waits for a person |
|---|---|
| Adding an observer for an outcome already listed | Adding, removing or changing an outcome in $\iota$ or $F$ |
| Adding a watched outcome | Marking an outcome assumed |
| | Removing or loosening an observer |
| | Any change that flips a verdict matching a person's label |
| | Changing the constraint $C$ |

Anything in neither column waits for a person.

**Keeping the person from being a bottleneck.** The person labels a small batch of trials from time to time and handles waiting changes in the same sitting. An automatically added observer can still be wrong. Verdicts it flips on unlabelled trials are marked not reviewed and go to the front of the next batch. A bad observer can therefore be live until that batch, but its verdicts are not presented as settled.

**What is taken on trust.** The checker's result is only as good as these, and the list is kept with the eval:

- The checker and sift's own code are correct.
- The record is what really happened: the runner, the sandbox and the stored files are honest.
- The assumptions listed by each observer are true.
- The person's labels are right.
- The synthetic trials are what they claim to be.
- $\iota$ and $F$ are what the person actually wants. Nothing in the checker can test this one.
