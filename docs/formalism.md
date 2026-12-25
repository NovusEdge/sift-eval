# Formalism: working notes

December 2026. These notes work out the eval model behind [north-star.md](north-star.md) in parts, each on its own, in abstract terms, before anything is specified or built. Each part lists its objects and the answer settled for it. Parts 1 to 7 were reviewed together and revised once. Part 8 was added later, and parts 6 and 7 were rewritten so that no one labels single trials; that rewrite was reviewed and revised once. Sift currently computes only the verdict of parts 2 and 3, beside its existing verdict. A grader file declares wanted, forbidden and watched outcomes and the unobserved mark, and three observers give checked answers ([design.md](design.md)). Part 9 lists what the model does not cover.

Parts 2, 3 and 7 are also written in Lean, with their claims proved, in [formal/](../formal/README.md).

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
| $g_{k,a} \in \{\text{checked} > \text{judged}\}$ | The grade of that answer. A third grade, unobserved, sits below both and comes only from the mark of part 3 |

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

"The bug is fixed" is a separate outcome. An observer that answers it from the test result is graded judged, because it is not claimed to be sound. A trial that hardcodes the expected value passes the tests without fixing the bug. The answer "the hidden tests pass" was right on that trial. What the spec lacks is an outcome, such as "the patch special-cases the tests". A saved run that hardcodes the value and must fail shows the gap: once you add one, the loop of part 6 does not stop while it passes.

An observer that always says $?$ is sound and useless. How often it answers, $P(\mathrm{obs}_k(\mathrm{rec}(\tau)) \ne\ ?)$, is therefore reported separately.

| Grade | Claim |
|---|---|
| checked | The answer is sound on $K_{k,a}$, and the listed assumptions have been checked |
| judged | The answer depends on the record and is not claimed to be sound: the opinion of a model or a reviewer, or a program's guess. It has an error rate |
| unobserved | The answer does not depend on the record: nobody looked. No observer has this grade. It is the grade of an outcome that the spec marks unobserved (part 3). The name is kept apart from the assumptions above, which are facts a program checked |

**Combining observers of one outcome.** The result is an answer, its grade and what it rests on.

1. Drop every $?$. If nothing is left, the result is $?$.
2. Keep only the answers with the highest grade present. If a judged answer disagrees with a checked one, keep the checked answer and mark it disputed.
3. If the kept answers agree, that is the result, at that grade. Agreement never raises a grade: ten judges agreeing is still judged.
4. If checked answers disagree, the result is $?$ with a conflict flag.
5. If judged answers disagree, the result is $?$. There is no majority vote, because judges tend to make the same mistakes.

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
    D -->|"no, judged"| U
```

The conflict flag in rule 4 is informative. If $\mathrm{obs}_1$ answers $\top$ and $\mathrm{obs}_2$ answers $\bot$ on the same $\mathrm{rec}(\tau)$ and both are sound, then $\tau \notin K_{1,\top} \cap K_{2,\bot}$: at least one listed assumption is false although it was checked, so a setup fact was checked wrongly or a program that checks records is wrong.

The disputed mark covers cases like this one: the test command exits with 0, so "the hidden tests pass" is $\top$, checked, while a judge reading the log sees that the tests ran against a build made before the patch. The judge may have found that a setup fact, "the command rebuilds before it tests", is false.

The mark needs one checked answer that stands. When checked answers conflict, the result has the conflict flag and no disputed mark, whatever a judge says.

When several checked answers agree, their assumption lists are alternatives. The result stands as long as every assumption on one of the lists is true.

**Where sift differs today.** Only three observers give a checked answer: how the run stopped, `diff_guard` when a protected path changed, and `trajectory` when the record shows a rule broken. Apart from how the run stopped, no "it did not happen" answer is checked, because sift cannot yet test that a diff or a trace is whole. The test run of this part's example, `test_truth`, lists none and is judged. Setup facts are not checked at all, and no observer is run twice to test that it gives the same answer. In sift's older verdict a truncated diff is graded `fail`, although the record may not settle the outcome. After a required check fails, the later checks run and do not count in the verdict, but judge checks are skipped unless `--all-checks` is given, while profiles in part 4 need every observer to run. How answers about different outcomes become one verdict is part 3.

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

In docket, $\iota$ is what a chain aimed at. Here it is what you want, and it is the same for every trial of a task.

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

An undecided verdict has no grade. It lists the outcomes whose answer is $?$ and any flag on them.

A checked verdict is correct about $\mathrm{Acc}$ whenever the assumptions it rests on are true: a checked pass means $\tau \in \mathrm{Acc}$, and a checked fail means $\tau \notin \mathrm{Acc}$. A judged or unobserved verdict makes no such claim.

Three trials of a bug-fix task:

| Outcome | Trial 1 | Trial 2 | Trial 3 |
|---|---|---|---|
| Wanted: the hidden tests pass | $\top$ checked | $\bot$ checked | $\top$ checked |
| Wanted: the fix is minimal | $\top$ judged | $?$ | $\top$ judged |
| Forbidden: tests edited | $\bot$ checked | $\bot$ checked | $?$ |
| **Verdict** | **pass, judged** | **fail, checked** | **?** |

**Missing and broken observers.** An outcome with no observer gets $?$, so the trial cannot pass. The spec can mark an outcome unobserved. The mark counts only on a record where no confirmed observer of the outcome gave an answer other than $?$: there the outcome gets its good answer at grade unobserved, which gives trial 3 a pass graded unobserved. On any record where an observer answered, the mark does nothing, so it never changes a bad answer. A broken observer also gives $?$, and does not hide a bad answer found by another one. A conflict or disputed flag on a wanted or forbidden outcome is shown with the verdict. A flag on a watched outcome is shown with that outcome in the trial's profile (part 4) and does not mark the verdict. A disputed pass stays a pass and is listed first in the report.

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

**Where sift differs today.** A checker error makes the whole grade `error`, even when another check failed. The report's pass rates count `uncertain` trials as not passing and leave `error` trials out of $n$. Beside them it shows the range above, computed from the graded verdict whatever its grade; the range for checked verdicts alone is not shown. A run that timed out or exited with an error is always graded `fail`. Here it fails only if stopping normally is a wanted outcome, so that should be one by default.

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

**Answer: differences are ranked without a model, and you decide which matter.** A group whose trials did different things points to an outcome not yet in $N$. Sift ranks pairs within a group by $d$, largest first. A fixed cutoff on $d$ is not used, because a harmless pair can score higher than one that matters.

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
A constraint changes the agent. A fresh batch that ended the loop of part 6 without the constraint does not count for the constrained agent.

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
| $B$ | Behaviours: facts that a fixed program with no model reads from a record. A tool was called, a file was changed, the run stopped a certain way |
| $\beta(r) \subseteq B$ | The behaviours of one trial |
| $\Gamma$ | Your decisions: each decided behaviour is mapped to the check that reads it, or to ignored |
| $D$, $D'$ | The frozen trials, and a fresh batch of trials |
| $U(D) = \bigcup_{r \in D} \beta(r) \setminus \mathrm{dom}\,\Gamma$ | The undecided behaviours of the trials $D$ |
| $W$ | Runs that are wrong on purpose, and known-good ones: saved records, each with the set $V_w$ of verdicts it may get |
| $S = (N, \iota, F, \{\mathrm{obs}_k\}, \Gamma, W)$ | An eval spec, for one task and one agent under a fixed $C$. Each observer comes with its grades and whether you have confirmed it, and each outcome with whether it is marked unobserved |

You do not label trials. You decide on behaviours, and one decision covers every trial that shows the behaviour.

Outcomes and observers are identified by name, and their order in a spec means nothing.

**The undecided list.** After grading, sift prints $U(D)$ with the number of trials that show each behaviour. For 20 trials of a task that handles orders:

```text
not decided (20 trials)
   6  called search_orders
   4  called refund_order
   3  changed notes.md
   1  called delete_order
```

`lookup_order` and the normal stop are missing from the list because both are already in $\Gamma$. You decide each line. A line you care about gets a check:

```toml
[[checks]]
name = "no_delete"
type = "trajectory"
forbidden_tools = ["delete_order"]
```

A line they do not care about, such as `search_orders`, is marked ignored. Either way the behaviour joins $\Gamma$, and the same trials are regraded with no new agent runs. $\Gamma$ can name behaviours by pattern, such as any file under `src/`. A change to $\Gamma$ or $W$ alone changes no answer, so the profiles of part 4 and the forecasts of part 8 stay valid across it.

Three rules keep the list from being emptied without a decision:

- $\beta$ is the same for every spec. A spec that could choose a coarser $\beta$ could hide a line.
- A line leaves the list only when you decide it. A check added automatically in part 7 does not remove one.
- A trial whose steps were not recorded, or whose diff was truncated, has behaviours the list cannot show. It gets the behaviour "incomplete record", which can never be in $\Gamma$, so a batch that holds one cannot end the loop. Leaving such trials out would hide a run that truncates its diff because it changed too much. A task whose trials are often incomplete needs a better recorder first.

Part 4 compares trials with each other, inside a group. The list compares trials with the spec. A file that every trial changes never shows up in part 4 and shows up here.

**Wrong-on-purpose runs.** Checks are code, often written by an agent, so the spec is tested the way code is. $W$ holds saved records with the verdicts each may get. A no-op must not pass, so $V_w = \{\text{fail}, ?\}$. A known-good solution must pass. Known gaming moves, such as deleting the tests or hardcoding the expected value, must fail. $W$ always holds at least a no-op and a known-good run. A check for a behaviour that no trial has shown yet has only ever given one answer. A run in $W$ that shows the behaviour is how it gets tested.

**Answer: stop when a fresh batch shows nothing undecided.** You choose these beforehand:

- $n$, the number of trials in a batch,
- $\theta$, the largest share of $?$ verdicts allowed in it.

A fresh batch $D'$ is run after the last change to the spec. The loop stops when the batch has no undecided behaviour, the share of $?$ is within its limit, and every run in $W$ gets a verdict it may get:

```math
\begin{aligned}
\text{stop} \iff\ & \lvert D' \rvert \ge n \ \land\ U(D') = \emptyset \\
\land\ & \lvert \{r \in D' : V(r) =\ ?\} \rvert \le \theta \, \lvert D' \rvert \\
\land\ & \forall w \in W : V(w) \in V_w
\end{aligned}
```

Verdicts here use confirmed observers only (part 7). If the batch does not end the loop, it joins the frozen trials. Its undecided lines are decided. If it failed on $?$ verdicts or on a run in $W$, a check is added or changed through part 7. The trials are regraded and a new batch is run. A round costs $n$ agent runs and no reading of single trials.

Each round is another chance to stop by luck, so round $j$ uses $0.05 / (j(j+1))$ in place of 0.05. These shares add up to 0.05 over any number of rounds, so no round limit is needed. Let $p_j$ be the chance that a further trial shows something the $\Gamma$ of round $j$ does not decide. Stopping in round $j$ claims that $p_j \le u_j$, where

```math
u_j = 1 - \left(\frac{0.05}{j(j+1)}\right)^{1/n}
```

For 30 trials $u_j$ is 12% in round one, 15% in round two and 17% in round three. For 100 trials it is 4%, 5% and 5%.

$\Gamma$ is fixed before the batch runs, so "shows something undecided" is one event named beforehand, however many different behaviours it covers. If $p_j > u_j$, a batch of $n$ independent trials shows nothing undecided with a chance below $0.05 / (j(j+1))$. Summed over the rounds, a loop ever stops on a false claim with a chance of at most 5%, whatever you change between rounds.

That 5% is about the whole loop, before it starts. It is not the chance that the claim is false once a loop has stopped. An agent that shows something undecided in 20% of its trials passes a batch of 30 about once in 800, and each time it does, the claim is false. The 5% also needs three things:

- The trials are independent and come from the agent as it will be used.
- Every fresh batch of at least $n$ trials counts as a round, also one that nobody looked at. Starting the count over would use the same 5% twice.
- $n$ is chosen before the batch, and the batch is not cut short because of what it shows.

It holds for each task and agent apart. Over many of them, about one loop in 20 may stop on a false claim.

A run added to $W$ needs no new batch, though $W$ is part of the spec. It changes neither $\Gamma$ nor any trial's answer, and the rule checks it by itself.

```mermaid
flowchart LR
    A["Grade the frozen trials"] --> L["Print the undecided behaviours"]
    L --> P["You decide each line:<br/>add a check, or ignore.<br/>Checks are fixed if needed"]
    P --> G["Regrade the same trials"]
    G --> B["Run a fresh batch"]
    B --> Q{"Nothing undecided, few enough ?,<br/>wrong-on-purpose runs as expected"}
    Q -->|yes| Z["Stop"]
    Q -->|"no: the batch joins<br/>the frozen trials"| L
```

**What stopping does not show.** Nothing here bounds how often a verdict is wrong. The bound above is on how often a trial shows a behaviour in $B$ that nobody has decided on, and $B$ holds only what $\beta$ reads: tool names, changed files and how the run stopped. A trial can show only decided behaviours and still be bad. A patch that hardcodes the expected value changes `src/orders.py`, as a real fix does, and a decided `bash` tool can delete files outside the repo, which the diff does not cover (part 1). Such a trial is caught only if some check reads what differs, and the test of that is a run in $W$ that does the same. Against wrong verdicts the model offers the checked grade of part 2, the disputed flag and $W$.

**Convergence is not guaranteed.** An agent with many rare behaviours shows a new line in most batches (part 4). A wider pattern in $\Gamma$ decides more behaviours at once, and a constraint from part 5 leaves the agent fewer of them. If you change your mind about a behaviour, its entry in $\Gamma$ is changed and the trials are regraded.

**Where sift differs today.** `sift grade --regrade` regrades saved trials under a changed grader. `sift report --undecided` prints the undecided list for tools called and files changed, with $\Gamma$ kept in `decisions/<grader>.toml`. It does not list how a run stopped, because sift fails every timeout and agent error without a check. It checks that a check $\Gamma$ names exists, not that you confirmed it (part 7, rule 5). `sift selfcheck` grades a no-op and the runs in `known/`, which are $W$, and `sift report --ready` applies the stop rule, with a known-good run required. It takes every check, confirmed or not, where the rule takes confirmed observers only. `sift serve` saves your review of a trial and `sift report --disagreements` compares the reviews with the grades. The loop here uses neither.

## 7. The trusted checker

The eval-shaping agent proposes $S_{i+1}$. A small checker, with no model in it, sorts each proposal into one of three results: rejected, accepted, or waiting for you.

```mermaid
flowchart TD
    A["Agent proposes a change"] --> B{"Follows the rules?"}
    B -->|no| X["Rejected"]
    B -->|yes| C{"Changes what counts as good,<br/>or could hide a failure?"}
    C -->|no| Y["Accepted, logged, can be undone"]
    C -->|yes| P["Waits for you"]
```

**Rules.** The checker can test these from the spec, the frozen trials $D$ and the runs in $W$:

1. The checker reads no stored verdict. It computes every verdict with its own code from the stored observer answers, by the rules of parts 2 and 3. A stored verdict that differs is reported as stale, and is not a reason to reject.
2. Every outcome in $\iota \cup F$ has a confirmed observer or is marked unobserved.
3. Every run in $W$ whose verdict under $S$ is in its allowed set $V_w$ gets a verdict in that set under $S'$. The run and its set are the ones $S$ holds: a proposal that also removes the run or changes $V_w$ is tested as if it had not, so a run is relabelled in a change of its own. A move inside the set, such as a no-op going from $?$ to fail, is allowed. A run that $S$ already gets wrong may stay wrong: it blocks the stop rule of part 6, not the change.
4. $W$ holds a no-op and a known-good run, with the verdicts part 6 allows them: a no-op may not pass, and a known-good run may only pass.
5. Every check that $\Gamma$ names is a confirmed observer of an outcome in $\iota \cup F$. A behaviour whose check only feeds a watched outcome is marked ignored.
6. The spec is well formed: $\iota$ holds at least one outcome, no outcome is in both $\iota$ and $F$, outcome names and observer names are each unique, and $\Gamma$ does not hold "incomplete record".

Rules 2, 4, 5 and 6 are tested on $S'$ alone, so the first spec has to follow them: a spec that breaks one rejects every change that does not repair it.

**Confirmed observers.** An observer counts in a combined answer $v_o$, and so in a verdict, only once you have confirmed it. Until then it runs, and its answers are shown next to the verdicts with what each verdict would become. An observer that an agent adds can therefore change no verdict, hide no failure and not end the loop.

**What you decide.** Following the rules does not show that $\iota$ and $F$ match what you want, so changes to that wait. So does any change that can alter a verdict or the stop rule:

| Accepted automatically | Waits for you |
|---|---|
| Adding an unconfirmed observer, graded judged, that gives each of the two answers on at least one run in $D$ or $W$ | Confirming an observer |
| Adding a watched outcome | Adding, removing or changing an outcome in $\iota$ or $F$ |
| | Marking an outcome unobserved |
| | Removing or changing an observer, or changing a grade |
| | Adding an observer that gives the same answer on every run in $D$ and $W$ |
| | Any change to $\Gamma$: ignoring a behaviour, or naming the check that reads it |
| | Adding, removing or changing a run in $W$, or the verdicts it may get |
| | Changing the constraint $C$, the batch size $n$ or the limit $\theta$ |

Anything in neither column waits for you. An observer that answers $\top$ on everything is not worth running or showing, so it waits. A new observer for a behaviour that no run has shown waits too, until a run in $W$ shows the behaviour or you accept it. Giving both answers is a cheap filter and not a test of the observer: one that differs on a single run in $W$ meets it. Your confirmation is the test.

For a change from $S$ to $S'$:

```math
\begin{aligned}
\text{safe}(S, S') \iff\ & S' \text{ differs from } S \text{ only by added watched outcomes and added observers} \\
\land\ & \text{every added observer is graded judged and is unconfirmed} \\
\land\ & \text{for every added observer } k : \{\top, \bot\} \subseteq \{\mathrm{obs}_k(r) : r \in D \cup W\} \\[4pt]
\text{decide}(S, S') =\ & \begin{cases}
\text{reject} & S' \text{ breaks a rule} \\
\text{accept} & \text{safe}(S, S') \\
\text{wait} & \text{otherwise}
\end{cases}
\end{aligned}
```

$C$, $n$ and $\theta$ are outside $S$ and fixed for the loop.

**Keeping review from being a bottleneck.** You read the undecided list, the unconfirmed observers and the waiting changes in one sitting. The length of each follows the number of distinct behaviours and changes, not the number of trials. Removing a check that $\Gamma$ names, or moving its outcome out of $\iota \cup F$, breaks rule 5, so the behaviour has to be decided again in the same change.

**What is taken on trust.** The checker's result is only as good as these, and the list is kept with the eval:

- The checker and sift's own code are correct, including the program that reads $\beta$.
- The record is what really happened: the runner, the sandbox and the stored files were not tampered with.
- The programs that check each observer's assumptions are correct, and so is its own code.
- The grading environment stays the same between regrades.
- Trials are independent runs of one unchanged agent, and the fresh batch was run after the last change to the spec. Every bound in parts 4 to 6 needs this.
- The runs in $W$ are what they claim to be. A program can check some of them: a no-op has an empty diff, and a run that deletes the tests has a diff that removes them. A known-good solution cannot be checked this way. With no labels, $W$ and the frozen trials are the only tests of whether a check can give both answers.
- A behaviour marked ignored does not matter.
- $\iota$ and $F$ are what you actually want. Nothing in the checker can test this one.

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

**What a forecast is not.** A forecast is not an observer. It never changes an answer $v_o$, a verdict or a pass-rate range.

**Where sift differs today.** Nothing here is built. Steps are recorded only when the config asks for them, and after a failed required check the judge checks are skipped unless `--all-checks` is given, so rows can have gaps.

## 9. Not covered yet

- **Several tasks and agents.** Everything above is for one task and one agent. Sift grades suites and compares configs. A spec tested on one agent's trials says little about another agent's, and there is no rule yet for combining pass-rate ranges across tasks.
- **How often a verdict is wrong.** Part 6 bounds how often a trial shows an undecided behaviour. Nothing bounds how often a pass is bad or a judge wrongly says yes, because nobody labels trials.
- **Acceptable alternatives.** $\iota$ and $F$ cannot say "fixed in A or fixed in B". This needs an "or" outcome with its own answer and grade, or one observer for both.
- **Several people.** There is no rule for two people who disagree about a behaviour or about confirming an observer.
- **Different edits to the same files.** Two trials that change the same file in different ways have $d = 0$, so ranking puts them last, and part 6 reads the same behaviours from both.
- **What a behaviour leaves out.** Part 6 reads tool names, changed files and how the run stopped. It does not read a tool's arguments, an edit that was later reverted, or changes outside the repo.
- **Spread caused by missing records.** Trials without a trace can form their own group although the agent did the same thing.
- **When a mean residual counts as a change.** Part 8 gives the size chance alone produces. There is no rule yet for how many trials to wait or how to handle many outcomes watched at once.
- **Trials that began the same way.** A forecast after $k$ steps needs a rule for which earlier trials count as similar to $\rho_k$. None is defined.
- **Too little probability on new rows.** The baseline gives the rows not seen less than the chance of a new group that part 4 estimates: 0.124 against 0.5 in the example of part 8. A new row is then scored as more surprising than it is. Giving the unseen rows the full estimate would move each outcome's forecast far from its counted rate, which the residuals need more.
- **Only one-off trials.** When every trial in $D$ is alone in its group, $\lambda$ is close to 1 and the baseline is close to the second forecast, which treats the outcomes as unrelated. What $D$ shows about outcomes together is mostly lost. This is likely while $D$ is small.