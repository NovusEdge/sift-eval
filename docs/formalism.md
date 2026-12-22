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
| $R \subseteq T \times O$ | Realization: $(\tau, o) \in R$ when trajectory $\tau$ makes $o$ true |
| $\mathrm{obs}_k : T \to \{\top, \bot, ?\}$ | An observer: reports whether its outcome holds, or that it cannot tell |
| $g_k \in \{\text{checked} > \text{judged} > \text{assumed}\}$ | The evidence grade of observer $k$ |

$R$ is never seen directly. Sift sees only observer outputs, and each observer can be wrong. This part is where "sift cannot see outcomes" gets an exact statement.

**Question:** what does it mean for an observer to be sound for an outcome, and how does a grade's evidence combine when one outcome has several observers?

## 3. Intent and acceptance

| Symbol | Meaning |
|---|---|
| $\iota \subseteq O$ | Wanted outcomes |
| $F \subseteq O$ | Forbidden outcomes |
| $\mathrm{Acc} = \{\tau : \iota \subseteq R(\tau),\ R(\tau) \cap F = \emptyset\}$ | Accepted trajectories |
| $P_A(\mathrm{Acc})$ | The probability the agent lands in $\mathrm{Acc}$; a pass rate estimates it |

Outcomes in $R(\tau) \setminus (\iota \cup F)$ are side effects that are neither required nor forbidden.

**Question:** a verdict computed from observers approximates membership in $\mathrm{Acc}$. How is that approximation stated, so that a verdict says what it rests on?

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
