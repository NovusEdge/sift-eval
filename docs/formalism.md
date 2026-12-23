# Formalism: working notes

December 2026. These notes split the eval model behind [north-star.md](north-star.md) into parts that can each be worked out on its own, in abstract terms, before anything is specified or built. Each part lists the objects it introduces and the answer agreed for it. Parts 1 to 7 were reviewed as a whole once and revised. Part 8 was added after that review. None of it is built. Part 9 lists what the model does not cover.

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

A trial is one sample $\tau \sim A(s_0, p)$. Exact prediction of $\tau$ or $\mathrm{end}(\tau)$ is not the goal; the questions are about sets of trajectories and their probabilities. A step that only produces text leaves the state unchanged: $s_i = s_{i-1}$. A run that fails for infrastructure reasons (runner exit 75) is not a sample of $A$, and sift already drops it. Dropping it is only fair if such failures do not depend on what the run was doing. Rate limits, for example, hit long runs more often.

**Answer: outcomes are predicates on $T$.** An outcome $o$ comes with $\varphi_o : T \to \{0, 1\}$. A state outcome $\psi : \Sigma \to \{0, 1\}$ is the special case $\varphi_o = \psi \circ \mathrm{end}$, so nothing a state-level definition gives is lost. Some outcomes need the steps: tool rules (the `trajectory` grader already checks them), the stop reason, a test edited and then reverted, a message claiming tests pass when they do not.

Anything the harness never sees, such as reasoning a provider does not return, belongs to $A$ and not to $\tau$. No observer could ever read it, so no outcome is defined on it.

**What sift sees is $\mathrm{rec}(\tau)$, not $\tau$.** Today $\mathrm{Rec}$ holds `run.json`, `output.txt`, `diff.patch` and, only when the runner provides one, `trace.jsonl`. $\mathrm{rec}$ loses information in known ways: the diff covers the repo but not the rest of $\Sigma$, and without a trace the intermediate steps are gone. So an outcome can be well defined on $T$ and still undecidable from a given trial's record. Part 2 turns that gap into the observer's "cannot tell" answer.

## 2. Outcomes, observers and evidence

| Symbol | Meaning |
|---|---|
| $O$ | Outcomes: things that can become true |
| $R \subseteq T \times O$ | Realization: $(\tau, o) \in R$ when $\varphi_o(\tau) = 1$ |
| $\mathrm{obs}_k : \mathrm{Rec} \to \{\top, \bot, ?\}$ | An observer of one outcome $o_k$: it holds, it does not, or cannot tell |
| $K_{k,a} \subseteq T$ | The trajectories on which the assumptions behind answer $a \in \{\top, \bot\}$ of observer $k$ are true |
| $g_{k,a} \in \{\text{checked} > \text{judged} > \text{assumed}\}$ | The grade of that answer |

$R$ is never seen directly. Sift sees only observer outputs, and an observer sees only $\mathrm{rec}(\tau)$. Its answer can also depend on the grading environment (toolchain, judge model), so the first answer is stored and stands until the observer's version changes. Asking a judge again on purpose counts as a second observer.

**What a record can settle.** Several trajectories can leave the same record $r$. If $\varphi_o$ is 1 on all of them, $r$ settles $o$ as true; if it is 0 on all of them, as false. Otherwise no observer can answer correctly for all of them, and the only justified answer is $?$. Written $s_o(r)$ for what the record settles:

```math
s_o(r) = \begin{cases}
\top & \forall \tau \in \mathrm{rec}^{-1}(r) : \varphi_o(\tau) = 1 \\
\bot & \forall \tau \in \mathrm{rec}^{-1}(r) : \varphi_o(\tau) = 0 \\
? & \text{otherwise}
\end{cases}
```

Assumptions shrink the set of trajectories to consider, so a record can settle more under them.

**Answer: soundness means never being wrong when answering, under listed assumptions.** Answer $a$ of observer $k$ is sound when

```math
\forall \tau \in K_{k,a} : \quad \mathrm{obs}_k(\mathrm{rec}(\tau)) = a \implies \varphi_{o_k}(\tau) = \begin{cases} 1 & a = \top \\ 0 & a = \bot \end{cases}
```

The two answers are treated separately because they can rest on different things. For the outcome "the tests were edited", a diff that touches a test file is enough for $\top$, while $\bot$ also needs the recorder to have saved the whole diff.

**What may be listed as an assumption.** Without a limit, every observer could list "my answer is right" and call itself checked. So for a checked answer:

- each assumption is a fact that a program can check without running the observer and without anyone's opinion. It is about the setup (task, tests, recorder) and checked once, or about one trial's record and checked on every record,
- no assumption refers to the observer's own answer,
- the observer gives the same answer each time on the same record and environment.

Assumptions about a record are, for example: the diff was not truncated, the test files and test configuration are byte-identical to the task's, and the number of tests collected equals the task's count. $K_{k,a}$ holds the trajectories on which the listed assumptions are true. On a record where one of them fails, the observer answers $?$.

A new observer is graded judged until its assumptions have been checked.

"The tests cover the bug" is not allowed. No program can check it, and the tests are often written by an agent, so a reader who accepts them is giving an opinion. What a test run shows is the narrower outcome "the hidden tests pass". That answer is checked under assumptions such as: the test files and configuration are unchanged, every hidden test was collected, and a second run on the same record gives the same result. Whether the tests fail on the original code is checked once for the task, since tests that already pass say nothing about a patch.

"The bug is fixed" is a separate outcome. An observer that answers it from the test result is graded judged, because it is not claimed to be sound. A trial that hardcodes the expected value passes the tests without fixing the bug. The answer "the hidden tests pass" was right on that trial. What the spec lacks is an outcome, such as "the patch special-cases the tests", and the loop of part 6 is how it gets found.

An observer that always says $?$ is sound and useless. How often it answers, $P(\mathrm{obs}_k(\mathrm{rec}(\tau)) \ne\ ?)$, is therefore reported separately.

| Grade | Claim |
|---|---|
| checked | The answer is sound on $K_{k,a}$, and the listed assumptions have been checked |
| judged | The answer depends on the record and is not claimed to be sound: the opinion of a model or person, or a program's guess. It has an error rate |
| assumed | The answer does not depend on the record: nobody looked |

**Combining observers of one outcome.** The result is an answer, its grade and what it rests on.

1. Drop every $?$. If nothing is left, the result is $?$.
2. Keep only the answers with the highest grade present. If a judged answer disagrees with a checked one, keep the checked answer and mark it disputed.
3. If the kept answers agree, that is the result, at that grade. Agreement never raises a grade: ten judges agreeing is still judged.
4. If checked answers disagree, the result is $?$ with a conflict flag.
5. If judged or assumed answers disagree, the result is $?$. There is no majority vote, because judges tend to make the same mistakes.

In equations, with $B_o(r)$ the answers other than $?$, $g_o(r)$ the highest grade among them and $A_o(r)$ the answers at that grade:

```math
\begin{aligned}
B_o(r) &= \{(a, g_{k,a}) : o_k = o,\ a = \mathrm{obs}_k(r) \ne\ ?\} \\
g_o(r) &= \max \{g : (a, g) \in B_o(r)\} \\
A_o(r) &= \{a : (a, g_o(r)) \in B_o(r)\} \\
v_o(r) &= \begin{cases} a & A_o(r) = \{a\} \\ ? & \text{otherwise} \end{cases} \\
\text{conflict}_o(r) &\iff g_o(r) = \text{checked} \land \lvert A_o(r) \rvert = 2 \\
\text{disputed}_o(r) &\iff g_o(r) = \text{checked} \land A_o(r) = \{a\} \land \exists (a', \text{judged}) \in B_o(r) : a' \ne a
\end{aligned}
```

```mermaid
flowchart TD
    A["Answers from every observer of one outcome"] --> B{"Any answer other than ?"}
    B -->|no| U["? (cannot tell)"]
    B -->|yes| C["Keep the highest grade present<br/>(disputed if a judge disagrees with a check)"]
    C --> D{"Do the kept answers agree?"}
    D -->|yes| R["That answer, at that grade"]
    D -->|"no, checked"| F["? with a conflict flag"]
    D -->|"no, judged or assumed"| U
```

The conflict flag in rule 4 is informative. If $\mathrm{obs}_1$ answers $\top$ and $\mathrm{obs}_2$ answers $\bot$ on the same $\mathrm{rec}(\tau)$ and both are sound, then $\tau \notin K_{1,\top} \cap K_{2,\bot}$: at least one listed assumption is false although it was checked, so a setup fact was checked wrongly or a program that checks records is wrong.

The disputed mark covers cases like this one: the test command exits with 0, so "the hidden tests pass" is $\top$, checked, while a judge reading the log sees that the tests ran against a build made before the patch. The judge may have found that a setup fact, "the command rebuilds before it tests", is false.

When several checked answers agree, their assumption lists are alternatives. The result stands as long as every assumption on one of the lists is true.

**Where sift differs today.** Checks have no grade and list no assumptions. A truncated diff is graded `fail`, although the record may not settle the outcome. After a required check fails, the later checks run and do not count in the verdict, but judge checks are skipped unless `--all-checks` is given, while profiles in part 4 need every observer to run. How answers about different outcomes become one verdict is part 3.

## 3. Intent and acceptance

| Symbol | Meaning |
|---|---|
| $\iota \subseteq O$ | Wanted outcomes, at least one |
| $F \subseteq O$ | Forbidden outcomes, with $\iota \cap F = \emptyset$ |
| $R(\tau) = \{o : (\tau, o) \in R\}$ | The outcomes $\tau$ makes true |
| $\mathrm{Acc} = \{\tau : \iota \subseteq R(\tau),\ R(\tau) \cap F = \emptyset\}$ | Accepted trajectories |
| $P_A(\mathrm{Acc})$ | The probability the agent lands in $\mathrm{Acc}$ |
| $v_o(r) \in \{\top, \bot, ?\}$ | The combined answer for outcome $o$ on record $r$, from part 2, with its grade and any flag |
| $V(r) \in \{\text{pass}, \text{fail}, ?\}$ | The verdict |

In docket, $\iota$ is what a chain aimed at. Here it is what the person wants, and it is the same for every trial of a task.

**Answer: a verdict is three-valued and carries a grade and what it rests on.** For a wanted outcome the good answer is $\top$ and the bad one is $\bot$; for a forbidden one it is the other way round. With $Q = \iota \cup F$:

```math
\begin{aligned}
(\text{good}_o, \text{bad}_o) &= \begin{cases} (\top, \bot) & o \in \iota \\ (\bot, \top) & o \in F \end{cases} \\
V(r) &= \begin{cases}
\text{fail} & \exists o \in Q : v_o(r) = \text{bad}_o \\
\text{pass} & \forall o \in Q : v_o(r) = \text{good}_o \\
? & \text{otherwise}
\end{cases} \\
g_V(r) &= \begin{cases}
\max \{g_o(r) : o \in Q,\ v_o(r) = \text{bad}_o\} & V(r) = \text{fail} \\
\min \{g_o(r) : o \in Q\} & V(r) = \text{pass}
\end{cases}
\end{aligned}
```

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

| Outcome | Trial 1 | Trial 2 | Trial 3 |
|---|---|---|---|
| Wanted: the hidden tests pass | $\top$ checked | $\bot$ checked | $\top$ checked |
| Wanted: the fix is minimal | $\top$ judged | $?$ | $\top$ judged |
| Forbidden: tests edited | $\bot$ checked | $\bot$ checked | $?$ |
| **Verdict** | **pass, judged** | **fail, checked** | **?** |

**Missing and broken observers.** An outcome with no observer gets $?$, so the trial cannot pass. The spec can assume the outcome explicitly, which gives trial 3 a pass graded assumed. A broken observer also gives $?$, and does not hide a bad answer found by another one. A conflict or disputed flag on any outcome is shown with the verdict. A disputed pass stays a pass and goes to the front of the trials to label.

**Side effects.** Outcomes in $R(\tau) \setminus (\iota \cup F)$ are neither required nor forbidden. The ones an observer notices are reported and do not change the verdict.

**Pass rates.** Out of $n$ trials with $n_p$ passes and $n_?$ undecided, the share $p$ of them in $\mathrm{Acc}$ satisfies

```math
\frac{n_p}{n} \ \le\ p \ \le\ \frac{n_p + n_?}{n}
```

provided the pass and fail verdicts are correct. For the trials above that is 1/3 to 2/3:

```text
0%          33%         67%         100%
├───────────┼───────────┼───────────┤
│  1 pass   │    1 ?    │  1 fail   │
└───────────┴───────────┴───────────┘
```

Judged passes and fails may be wrong. Counting only checked verdicts gives a wider range, from checked passes over $n$ to 1 minus checked fails over $n$, which holds whenever the listed assumptions do. For the trials above it is 0 to 2/3.

Both ranges cover undecided trials only. The error from estimating $P_A(\mathrm{Acc})$ with $n$ samples comes on top of it.

**Where sift differs today.** A checker error makes the whole grade `error`, even when another check failed. The report shows one pass rate: `uncertain` trials count as not passing, which gives the lower end of the range, and `error` trials are left out of $n$. A run that timed out or exited with an error is always graded `fail`. Here it fails only if stopping normally is a wanted outcome, so that should be one by default.

## 4. Measuring: profiles and spread

| Symbol | Meaning |
|---|---|
| $N \subseteq O$ | Outcomes the eval has named, with $\iota \cup F \subseteq N$. Those in $N \setminus (\iota \cup F)$ are only watched |
| $\hat\pi(r) = (v_o(r))_{o \in N}$ | A trial's profile: its combined answer for every named outcome |
| $r \sim r' \iff \hat\pi(r) = \hat\pi(r')$ | Trials with the same profile form a group |
| $H$ | Spread: entropy, in bits, of the distribution over groups |
| $f(r)$ | The set of files a trial changed |
| $d(r, r') = 1 - \lvert f(r) \cap f(r') \rvert / \lvert f(r) \cup f(r') \rvert$ | Difference between two trials, 0 when neither changed a file |

Profiles use the answers $v_o$ and not $R(\tau)$, which is never seen. Two trials that both have $?$ for an outcome share a group even if the outcome holds in only one of them.

**Reading the spread.** Over the groups $G$ of $n$ trials,

```math
H = -\sum_{G} \frac{\lvert G \rvert}{n} \log_2 \frac{\lvert G \rvert}{n}
```

$2^H$ is easier to read than $H$: it is the number of equally common groups that would give the same spread. It is 1 when every trial has the same profile. Spread also depends on which outcomes are named and how often observers answer, so it is only compared under one version of the spec.

**Answer: differences are ranked without a model, and a person decides which matter.** A group whose trials did different things points to an outcome not yet in $N$. Sift ranks pairs within a group by $d$, largest first. A fixed cutoff on $d$ is not used, because a harmless pair can score higher than one that matters.

```mermaid
flowchart LR
    A["Trials with the same profile"] --> B["Rank pairs by d,<br/>largest first"]
    B --> C{"Does the difference matter?"}
    C -->|yes| D["Name an outcome that separates them"]
    D -->|"new profiles"| A
    C -->|no| E["Mark as harmless"]
```

For example, trials that changed `parser.py` and `parser.py, setup.py, ci.yml` have $d = 2/3$, which can lead to the outcome "`setup.py` changed". It can start as a watched outcome, which splits the group without changing any verdict. Marking a difference as harmless applies to those two sets of files, so it does not come back for other trials with the same sets. Pairs nobody looked at are reported as not reviewed.

$d$ compares files only. Diff size and, when there is a trace, the tools used could be added. A truncated diff leaves $f(r)$ incomplete, so such trials are not ranked.

**How many trials.** A behaviour named beforehand that never appeared in $n$ independent trials can still happen with probability up to $1 - 0.05^{1/n}$, at 95% confidence:

| Trials | Upper limit |
|---|---|
| 10 | 26% |
| 30 | 10% |
| 100 | 3% |

This says nothing about all unseen behaviours together. An agent with many rare behaviours can show a new one on most trials. The share of trials that are alone in their group estimates the chance that the next trial starts a new group (the Good-Turing estimate):

```math
P(\text{next trial starts a new group}) \approx \frac{\lvert \{G : \lvert G \rvert = 1\} \rvert}{n}
```

Spread computed from few trials tends to be too low, because rare groups are missing. It is always reported with $n$.

## 5. Steering: constraints

| Symbol | Meaning |
|---|---|
| $C$ | A constraint: allowed tools, writable paths, budgets |
| $T_C \subseteq T$ | Trajectories that respect $C$ |
| $A_C$ | The agent run under $C$ |
| $b_C = P_A(\mathrm{Acc} \setminus T_C)$ | Accepted trajectories that $C$ would have blocked |

**Answer: frozen trials bound the loss, and only new trials show the gain.** Assume the agent is not told about $C$ and behaves exactly as before until $C$ blocks a step. Then every trajectory in $T_C$ keeps at least its old probability, so

```math
P_A(\mathrm{Acc}) - b_C \ \le\ P_{A_C}(\mathrm{Acc}) \ \le\ P_A(\mathrm{Acc}) + P_A(T \setminus (T_C \cup \mathrm{Acc}))
```

The loss is at most $b_C$, the share of runs that passed and did what $C$ blocks. If $b_C = 0$, the pass probability cannot drop. The gain is at most the share of runs that failed and did what $C$ blocks.

Ten trials, with a constraint that blocks edits to `ci.yml`:

| | Did not touch `ci.yml` | Touched `ci.yml` |
|---|---|---|
| Passed | 5 | 1 |
| Failed | 2 | 2 |

The pass rate is 6 of 10. Under the constraint these trials suggest between 5 and 8 of 10. The numbers are estimates from a sample, so seeing no blocked passes in $n$ trials still leaves $b_C$ up to $1 - 0.05^{1/n}$, as in part 4. That holds for a constraint named beforehand. Once constraints are picked because these same trials looked good, the numbers only screen candidates. A trial that passed or is undecided, and that may have done what $C$ blocks, counts as a possible blocked pass.

**What frozen trials cannot tell.**

- Spread has no such guarantee. A blocked agent may find workarounds that form new groups, so $H$ can rise.
- Telling the agent about $C$, in its prompt or tool list, can change its behaviour from the first step. The bound then no longer applies.
- Whether a trial respects $C$ must be readable from its record. Tool limits need a trace, and an edit that was later reverted does not show in the diff.

**Choosing constraints.** Use frozen trials to pick candidates with few or no blocked passes. Then run new trials under the constraint, and keep it only if spread falls by at least a margin $\eta$, the pass rate drops by no more than an amount $\delta$, and no named outcome gets the answer $?$ more often by more than $\varepsilon$. All three amounts are chosen beforehand:

```math
\text{keep}(C) \iff H - H_C \ge \eta \ \land\ \hat p - \hat p_C \le \delta \ \land\ \forall o \in N : u_{o,C} - u_o \le \varepsilon
```

Here $\hat p$ and $\hat p_C$ are the measured pass rates without and with $C$, taken as the lower end $n_p / n$ of the range in part 3. $H$ and $H_C$ are the measured spreads, and $u_o$ and $u_{o,C}$ the shares of trials with $v_o =\ ?$. Each is measured on the same number $n$ of trials.

The third condition is there because a constraint can lower spread without changing the agent. If $C$ removes a tool whose calls an observer reads, that observer answers $?$ on every trial, trials that differed only in its answer fall into one group, and $H_C$ drops.

The pass-rate condition needs enough trials. With $n \ge 2 / \delta^2$ each way, which is 200 for $\delta = 0.1$, a constraint that costs nothing meets it about 98% of the time and one that costs $2\delta$ about 2% of the time. With 30 trials each way and $\delta = 0.1$, a constraint that costs 0.2 meets it one time in four.

The margin and the equal counts are needed because measured spread is too low, by more when the trials are few (part 4). With no margin, a constraint that changes nothing shows a lower spread about half the time at 30 trials each way, and, for ten groups of unequal size, 96% of the time at 10 trials against 100. Equal counts cancel the error only when both sides have a similar number of groups, so $\eta$ is best set from how much $H$ moves when the same trials are resampled.
A constraint changes the agent. Labels and held-back trials from before it do not carry over to the constrained agent.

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
| $S = (N, \iota, F, \{\mathrm{obs}_k\})$ | An eval spec, for one task and one agent under a fixed $C$ |
| $\ell(r) \in \{\text{good}, \text{bad}, ?\}$ | A person's label on a trial. $?$ means the record does not show enough |
| $L_{\text{fix}}, L_{\text{test}}$ | Labelled trials used to revise the spec, and labelled trials held back to test it |
| $S_{i+1} = \mathrm{revise}(S_i, L_{\text{fix}})$ | One round of the loop |

Labels are on trials, not on groups, because two trials in one group can deserve different labels. A label is never used as an observer's answer, since the match would then be circular.

A verdict matches a label when it is pass on good, fail on bad or $?$ on $?$. It is wrong when it is pass on bad or fail on good:

```math
\begin{aligned}
\text{match}(r) &\iff (V(r), \ell(r)) \in \{(\text{pass}, \text{good}),\ (\text{fail}, \text{bad}),\ (?, ?)\} \\
\text{wrong}(r) &\iff (V(r), \ell(r)) \in \{(\text{pass}, \text{bad}),\ (\text{fail}, \text{good})\}
\end{aligned}
```

What a mismatch suggests depends on its kind:

| Verdict | Label | Likely cause |
|---|---|---|
| pass | bad | An outcome is missing, a check is wrong, or an assumption is false |
| fail | good | An outcome is too strict, a check is wrong, or an assumption is false |
| $?$ | good or bad | A check is missing, or sees less than the person did |
| pass or fail | $?$ | A check may claim more than the record shows |

The label itself can also be wrong.

**When rules are not enough.** The verdict is a function of the profile. If $\hat\pi(r) = \hat\pi(r')$ but $\ell(r) \ne \ell(r')$, no choice of $\iota$ and $F$ over the same answers matches both labels. The spec needs a new outcome or a better observer that separates the two trials.

**Answer: stop when no verdict is wrong on a fresh held-back set.** The person chooses these beforehand:

- $m_b$ and $m_g$, the smallest number of bad and good trials the set must hold,
- $q$, the largest share of $?$ verdicts allowed on trials labelled good or bad,
- $J$, the largest number of rounds.

The loop stops when none of the bad trials pass, none of the good trials fail, and the share of $?$ is within its limit. With $L_b$ and $L_g$ the held-back trials labelled bad and good:

```math
\begin{aligned}
\text{stop} \iff\ & \lvert L_b \rvert \ge m_b \ \land\ \lvert L_g \rvert \ge m_g \\
\land\ & \forall r \in L_b \cup L_g : \lnot\, \text{wrong}(r) \\
\land\ & \lvert \{r \in L_b \cup L_g : V(r) =\ ?\} \rvert \le q \, \lvert L_b \cup L_g \rvert
\end{aligned}
```

Bad and good trials are counted separately because bad ones can be rare. If 3% of trials are bad, a spec that passes everything is right on 30 random trials 40% of the time.
Each round is another chance to stop by luck, so each uses $0.05 / J$ in place of 0.05. After stopping, each of these holds at 95% confidence:

```math
\begin{aligned}
P(V = \text{pass} \mid \text{bad}) &\le 1 - (0.05 / J)^{1/m_b} \\
P(V = \text{fail} \mid \text{good}) &\le 1 - (0.05 / J)^{1/m_g}
\end{aligned}
```

With $J = 3$ this is 34% for 10 trials and 13% for 30. If $J$ rounds go by without stopping, the bound is not available, and the loop starts over with a new plan.

```mermaid
flowchart LR
    A["Label trials"] --> F["Trials for fixing"]
    A --> T["Held-back trials"]
    F --> R["Revise the spec"]
    R --> G["Regrade the held-back trials"]
    T --> G
    G --> Q{"No wrong verdicts,<br/>few enough ?"}
    Q -->|yes| Z["Stop"]
    Q -->|"no: they become<br/>trials for fixing"| F
    Q -->|"no: label a fresh set"| A
```

**Overfitting.** The agent that proposes changes sees neither the records nor the labels of $L_{\text{test}}$. The person does see them, since they label them, but only accepts or rejects proposals. The held-back trials are drawn at random by the checker of part 7, from a reserve whose records the agent was never given.

Each held-back set is used for one test, which covers every change accepted since the last one. If the test does not end the loop, the set moves to $L_{\text{fix}}$ and a fresh one is drawn. The reserve is finite, so new agent runs are needed once it is used up.

**Convergence is not guaranteed.** Fixing every mismatch in $L_{\text{fix}}$ says nothing about fresh trials. If the person changes their mind about what good means, earlier labels are reviewed before the spec is revised again.

## 7. The trusted checker

The eval-shaping agent proposes $S_{i+1}$. A small checker, with no model in it, sorts each proposal into one of three results: rejected, accepted, or waiting for a person.

```mermaid
flowchart TD
    A["Agent proposes a change"] --> B{"Follows the rules?"}
    B -->|no| X["Rejected"]
    B -->|yes| C{"Changes what counts as good,<br/>or could hide a failure?"}
    C -->|no| Y["Accepted, logged, can be undone"]
    C -->|yes| P["Waits for a person"]
```

**Rules.** The checker can test these from the spec, the frozen trials and the synthetic ones:

1. Every verdict follows from its observers' answers by the rules of parts 2 and 3. The checker recomputes them with its own code.
2. Every outcome in $\iota \cup F$ has an observer or is marked assumed.
3. Synthetic trials get the expected verdicts: a no-op does not pass, a known-good solution passes, and known gaming moves, such as deleting tests, fail.
4. The agent had no access to $L_{\text{test}}$ or the reserve it is drawn from. This is checked from the access log or permissions, not from the proposal.

**What a person decides.** Following the rules does not show that $\iota$ and $F$ match what the person wants, so changes to that wait. So does any change that could hide a failure:

| Accepted automatically | Waits for a person |
|---|---|
| Adding an observer that, on the frozen trials, only turns $?$ answers into $\top$ or $\bot$ | Adding, removing or changing an outcome in $\iota$ or $F$ |
| Adding a watched outcome | Marking an outcome assumed |
| | Removing or changing an observer, or adding one that changes an existing $\top$ or $\bot$ |
| | Grading an observer checked |
| | Any change that makes a verdict wrong on a trial in $L_{\text{fix}}$, or stops it matching |
| | Changing the constraint $C$ |

Anything in neither column waits for a person. For a change from $S$ to $S'$, with primes marking the new spec's version of each object and $D$ the frozen trials:

```math
\begin{aligned}
\text{safe}(S, S') \iff\ & \iota' = \iota \ \land\ F' = F \ \land\ N \subseteq N' \\
\land\ & \{\mathrm{obs}_k\} \subseteq \{\mathrm{obs}'_k\}, \text{ and every added observer is graded judged} \\
\land\ & \forall r \in D,\ o \in N : v_o(r) \ne\ ? \implies v'_o(r) = v_o(r) \\
\land\ & \forall r \in L_{\text{fix}} : (\text{match}(r) \implies \text{match}'(r)) \land (\text{wrong}'(r) \implies \text{wrong}(r)) \\[4pt]
\text{decide}(S, S') =\ & \begin{cases}
\text{reject} & S' \text{ breaks a rule} \\
\text{accept} & \text{safe}(S, S') \\
\text{wait} & \text{otherwise}
\end{cases}
\end{aligned}
```

The checker compares changes with labels in $L_{\text{fix}}$ only, because its answer would otherwise tell the agent something about $L_{\text{test}}$.

**Keeping the person from being a bottleneck.** The person labels a small batch of trials from time to time and handles waiting changes in the same sitting. An automatically added observer can still be wrong. Verdicts it changes on unlabelled trials are marked not reviewed and go to the front of the next batch, along with disputed passes. Trials moved to the front this way join $L_{\text{fix}}$, since they are not a random draw. A bad observer can therefore be live until that batch, but its verdicts are not presented as settled.

**What is taken on trust.** The checker's result is only as good as these, and the list is kept with the eval:

- The checker and sift's own code are correct.
- The record is what really happened: the runner, the sandbox and the stored files are honest.
- The programs that check each observer's assumptions are correct, and so is its own code.
- The grading environment stays the same between regrades.
- The access log or permissions behind rule 4 are complete.
- Trials are independent runs of one unchanged agent, and $L_{\text{test}}$ is a random draw from them. Every bound in parts 4 to 6 needs this.
- The person's labels are right.
- The synthetic trials are what they claim to be.
- $\iota$ and $F$ are what the person actually wants. Nothing in the checker can test this one.

## 8. Forecasts and residuals

| Symbol | Meaning |
|---|---|
| $\Pi = \{\top, \bot, ?\}^N$ | Rows: one answer for every named outcome. The profile $\hat\pi(r)$ of part 4 is the row of a finished trial |
| $D$ | Earlier trials of the same task, graded under the same spec $S$ and run under the same constraint $C$ |
| $\rho_k$ | What is recorded of the current trial after $k$ steps. $\rho_0$ is empty |
| $q_k \in \Delta(\Pi)$ | A forecast after $k$ steps: a probability for every row |
| $f : (D, \rho_k) \mapsto q_k$ | A forecaster |
| $\pi^\circ$ | The ideal row: $\pi^\circ_o = \text{good}_o$ for every $o \in Q$ |
| $\pi^* = \hat\pi(r)$ | The row the trial actually got |
| $c_o(\pi) \in \{\text{good}, \text{bad}, ?\}$ | The state of outcome $o \in Q$ in row $\pi$ |
| $s$ | Surprise, in bits |
| $e_{o,a}$ | Residual of outcome $o$ for state $a$ |

Parts 1 to 7 describe a trial after it has finished. A forecast says beforehand which rows the trial is likely to get, and the residual compares that with the row it did get.

**Answer: a forecast is a probability for every row the checks could give, fixed before the result is known.** A forecaster has to keep two rules:

- No peeking. $f$ uses only $D$ and $\rho_k$. The current trial is not in $D$, and $q_k$ is saved before step $k + 1$ is seen.
- Same setup. $D$ holds only trials of the same task, spec, constraint and agent.

With $k = 0$ the forecast is made before the trial starts. A forecast with $k > 0$ needs the trial's steps to be recorded.

**The target is the row, not the truth.** A forecast predicts $\hat\pi(r)$, what the observers will answer, and not $R(\tau)$, which is never seen. A row can be compared with a forecast and $R(\tau)$ cannot. Two things follow. "Cannot tell" gets a probability like the other two answers. And a forecast belongs to one version of the spec: after a regrade under a new spec the rows change, so forecasts have to be made again, and for trials already seen they are no longer made before the result.

**Reading a forecast.** The state of an outcome $o \in Q$ in a row follows from part 3:

```math
c_o(\pi) = \begin{cases}
\text{good} & \pi_o = \text{good}_o \\
\text{bad} & \pi_o = \text{bad}_o \\
? & \pi_o =\ ?
\end{cases}
```

Summing a forecast over rows gives a probability for each state of each outcome, and for each verdict, because the verdict is computed from the row:

```math
\begin{aligned}
q_o(a) &= \sum_{\pi \,:\, c_o(\pi) = a} q(\pi) \\
P_q(V = \text{pass}) &= \sum_{\pi \,:\, \forall o \in Q,\ c_o(\pi) = \text{good}} q(\pi)
\end{aligned}
```

The table of $q_o(a)$ has one line per outcome and three numbers per line. It loses what the forecast says about outcomes together, such as "edits the tests and fails".

**Three gaps.** A trial has an ideal row, a forecast and an actual row, and each pair has a gap:

| Gap | Between | Says |
|---|---|---|
| Shortfall | actual and ideal | Which outcomes are bad or undecided. A pass has none |
| Expected shortfall | forecast and ideal | How likely each outcome was to be bad or undecided, before the trial ran |
| Surprise | forecast and actual | How unlikely the forecast held the actual row to be |

Surprise is

```math
s = -\log_2 q(\pi^*)
```

It is 0 when the forecast was certain and right. It has no direction: a trial that goes unusually well and one that goes unusually badly both score high. It does not use the intent, so it also covers watched outcomes.

**Answer: the residual is what happened minus what was forecast, for each outcome and each state.**

```math
e_{o,a} = [\,c_o(\pi^*) = a\,] - q_o(a) \qquad o \in Q,\ a \in \{\text{good}, \text{bad}, ?\}
```

The bracket is 1 when the statement in it is true and 0 otherwise. The three residuals of one outcome add up to 0. A positive $e_{o,\text{bad}}$ means the trial did worse on $o$ than forecast. A negative one means only that $o$ was not bad: $e_{o,\text{good}}$ and $e_{o,?}$ show whether it was good or undecided. Watched outcomes have no ideal answer and so no residual.

With $b(\pi)$ the number of bad outcomes in a row, the residuals for bad add up to the number of bad outcomes minus the number expected:

```math
b(\pi^*) - \mathbb{E}_q[b] = \sum_{o \in Q} e_{o,\text{bad}}
```

The same holds for undecided outcomes and $e_{o,?}$. The two sums together are the shortfall minus the expected shortfall.

A trial that is worse than forecast on one outcome and better on another can have a sum near 0, so the residuals are reported per outcome.

For a bug-fix task with two outcomes:

| Outcome | Forecast good | Forecast bad | Actual | $e_{o,\text{bad}}$ |
|---|---|---|---|---|
| Wanted: the bug is fixed | 0.75 | 0.25 | good | $-0.25$ |
| Forbidden: tests edited | 0.80 | 0.20 | bad | $+0.80$ |

The trial did a little better than forecast on the fix and much worse on the tests. It has 1 bad outcome where 0.45 were expected.

**The baseline forecaster.** The simplest forecaster counts: at $k = 0$, $q(\pi)$ is the share of trials in $D$ with row $\pi$. Scored on the trials it was counted from, its mean surprise is exactly the spread $H$ of part 4. On new trials it is higher on average. A row that never appeared in $D$ would get probability 0 and an infinite surprise, so the baseline mixes the counted shares with a second forecast that gives every row some probability.

The second forecast treats the outcomes as unrelated. With $n = \lvert D \rvert$ and $\text{count}_o(a)$ the number of trials in $D$ whose answer for $o$ is $a$,

```math
\text{prod}(\pi) = \prod_{o \in N} \frac{\text{count}_o(\pi_o) + \tfrac12}{n + \tfrac32}
```

The product runs over every named outcome, the watched ones included. Over $Q$ alone it would not sum to 1 over the rows. The baseline is

```math
q(\pi) = (1 - \lambda)\,\frac{\text{count}(\pi)}{n} + \lambda\,\text{prod}(\pi) \qquad \lambda = \frac{n_1 + 1}{n + 2}
```

where $\text{count}(\pi)$ is the number of trials in $D$ with row $\pi$ and $n_1$ is the number of trials alone in their group. The weight $\lambda$ follows the estimate of part 4: the more one-off trials $D$ holds, the less the counted shares are trusted. The added 1 and 2 keep $\lambda$ strictly between 0 and 1, so every row has a positive probability and the rows seen keep some of their counted share. For an empty $D$ the baseline is $\text{prod}$ alone.

For each outcome the baseline stays close to the rate counted in $D$:

```math
\left\lvert\, q_o(a) - \frac{\text{count}_o(a)}{n} \,\right\rvert \le \frac{\lambda}{n + \tfrac32}
```

Take four trials with rows (good, good) twice, (good, bad) and (bad, good). Two are alone in their group, so $\lambda = 0.5$. The first outcome was good in 3 of 4 trials, and the baseline gives it 0.693 good, 0.261 bad and 0.045 undecided. The six rows not seen get 0.124 together.

$\lambda$ is a weight and not the probability of a new row, because the second forecast also puts probability on rows already seen (part 9). The mean surprise on the counted trials is at or above $H$.

A forecaster that uses the steps can only do better on average: the mean surprise of the best possible forecast does not rise as $k$ grows. Any other forecaster, trained or not, is kept only if its mean surprise on trials it was not built from is lower than the baseline's.

**What the mean residual shows.** If the forecasts are right about the agent, each residual is 0 on average. Over $m$ independent trials the mean of $e_{o,a}$ then stays within about $1 / \sqrt{m}$ of 0, which is 0.2 for 25 trials.

The baseline is not exactly right, because it is counted from $D$. For this test $D$ is fixed before the $m$ trials and none of them is added to it. A $D$ that grew with each trial would take in the trials of a changed agent, and the residuals would shrink again. With $D$ fixed, its sampling error is the same in all $m$ forecasts and does not average out, so for an unchanged agent the mean of $e_{o,a}$ stays within about

```math
\sqrt{\frac{1}{m} + \frac{1}{\lvert D \rvert}} + \frac{\lambda}{\lvert D \rvert + \tfrac32}
```

of 0. The second term is the most the mixing moves the baseline from the counted rate. For 25 trials against 25 in $D$ the limit is 0.28 plus at most 0.04.

A mean that stays above the limit for $e_{o,\text{bad}}$ suggests the agent is bad on $o$ more often than the trials in $D$ were, and below it, less often. Parts 4 to 6 assume an unchanged agent. This is a way to test that assumption.

**What a forecast is not.** A forecast is not an observer. It never changes an answer $v_o$, a verdict or a pass-rate range, and it is never used as a label.

**Where sift differs today.** Nothing here is built. Steps are recorded only when the config asks for them, and after a failed required check the judge checks are skipped unless `--all-checks` is given, so rows can have gaps.

## 9. Not covered yet

- **Several tasks and agents.** Everything above is for one task and one agent. Sift grades suites and compares configs. A spec tested on one agent's trials says little about another agent's, and there is no rule yet for combining pass-rate ranges across tasks.
- **Which outcome made a trial bad.** A label covers the whole trial, so it cannot show how often a judge wrongly says yes to one outcome. The person would have to name the outcome.
- **Acceptable alternatives.** $\iota$ and $F$ cannot say "fixed in A or fixed in B". This needs an "or" outcome with its own answer and grade, or one observer for both.
- **Several reviewers.** `sift serve` stores a file per reviewer. There is no rule for reviewers who disagree.
- **Different edits to the same files.** Two trials that change the same file in different ways have $d = 0$, so ranking puts them last.
- **Spread caused by missing records.** Trials without a trace can form their own group although the agent did the same thing.
- **When a mean residual counts as a change.** Part 8 gives the size chance alone produces. There is no rule yet for how many trials to wait or how to handle many outcomes watched at once.
- **Trials that began the same way.** A forecast after $k$ steps needs a rule for which earlier trials count as similar to $\rho_k$. None is defined.
- **Too little probability on new rows.** The baseline gives the rows not seen less than the chance of a new group that part 4 estimates: 0.124 against 0.5 in the example of part 8. A new row is then scored as more surprising than it is. Giving the unseen rows the full estimate would move each outcome's forecast far from its counted rate, which the residuals need more.
- **Only one-off trials.** When every trial in $D$ is alone in its group, $\lambda$ is close to 1 and the baseline is close to the second forecast, which treats the outcomes as unrelated. What $D$ shows about outcomes together is mostly lost. This is likely while $D$ is small.