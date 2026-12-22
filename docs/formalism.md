# Formalism: working notes

December 2026. These notes split the eval model behind [north-star.md](north-star.md) into parts that can each be worked out on its own, in abstract terms, before anything is specified or built. Each part lists the objects it introduces and the question its session should answer. Nothing here is a design decision yet.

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
| $O_n \subseteq O$ | Outcomes the eval has named |
| $\pi(\tau) = R(\tau) \cap O_n$ | A trajectory's profile |
| $\tau \sim \tau' \iff \pi(\tau) = \pi(\tau')$ | Trials with the same profile fall in the same class |
| $H(\pi_* A)$ | Spread: entropy of the distribution over classes |

A class whose members still differ a lot points to an outcome not yet in $O_n$. A trial whose changes no named outcome covers is unexplained.

**Question:** how is "members still differ a lot" defined without a model, and how many trials does an estimate of spread need?

## 5. Steering: constraints

| Symbol | Meaning |
|---|---|
| $C$ | A constraint: allowed tools, writable paths, budgets |
| $T_C \subseteq T$ | Trajectories that respect $C$ |
| $C \le C' \Rightarrow T_{C'} \subseteq T_C$ | Tighter constraints allow fewer trajectories |
| $A_C$ | The agent run under $C$ |

**Question:** fewer allowed trajectories does not by itself mean lower spread or a higher pass rate. Under what conditions does tightening $C$ reduce $H$ without lowering $P_{A_C}(\mathrm{Acc})$?

## 6. Refinement and the loop

| Symbol | Meaning |
|---|---|
| $S = (O_n, \iota, F, \{\mathrm{obs}_k\}, C)$ | An eval spec |
| $S \preceq S'$ | $S'$ refines $S$: it names more outcomes, so its partition of trials is finer |
| $\ell : T/{\sim} \to \{\text{good}, \text{bad}\}$ | Human labels on classes |
| $S_{i+1} = \mathrm{revise}(S_i, \ell_i)$ | One round of the loop |

Collapsing and expanding are moves in this order: naming an outcome or tightening $C$ collapses, and widening $\iota$ or loosening $C$ expands.

**Question:** when does the loop converge, meaning the labels stop changing the spec? What stops it overfitting to the trials people happened to label?

## 7. The trusted checker

The eval-shaping agent proposes $S_{i+1}$; a small checker decides. This part lists what can be checked mechanically from frozen trials alone: that a verdict follows from observer outputs, that every outcome in $\iota \cup F$ has an observer, and that synthetic trials (a no-op diff, a known-good solution, known gaming moves) get the expected verdicts.

**Question:** what is the checker's trusted base, written the way Rattle's threat model writes its own, and what stays outside it (above all, whether $\iota$ matches what a person meant)?
