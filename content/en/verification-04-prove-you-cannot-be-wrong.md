---
slug: verification-04-prove-you-cannot-be-wrong
title: "Foundations of Program Verification (Part 4): Negating the Claim and Searching for Counterexamples"
date: 2026-12-30
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173270029
  date: 2026-12-30
translated: 2026-12-30
---
When a solver answers "unsat" for a verification task, that is usually exactly the answer we hoped for.

The verification tool asks one question: **is there any legal input on which the function produces a result that breaks the contract?** When this question has no solution, the function satisfies the verified property for every legal input.

This article reuses the increment function `inc` to show how code and contract turn into logic constraints, which conditions get negated, and why a value the tool considers possible can differ from what a real run produces.

## 1. From Code to Logic Constraints

The function below takes an 8-bit unsigned integer, requires the input to stay below 255, and promises that the return value exceeds the input.

```text
fn inc(x: u8) -> u8
  requires x < 255
  ensures  result > x
{
  return x + 1
}
```

Running this code needs a concrete value for `x`. Verification can leave `x` unknown, stand in `y` for the return value, and write down only the relations the two must satisfy. Such conditions are called **constraints**.

Suppose the function body were rewritten as `x = x + 1` followed by `return x`. The right side of the assignment reads the old value while the left writes the new one. Copied verbatim into the equation `x = x + 1`, it would demand that a number be one greater than itself.

Write `x₀` and `x₁` for the old and new values. Here `u8` addition is specified to wrap around on overflow, so 255 plus one gives 0; the assignment therefore produces the constraint `x₁ = (x₀ + 1) mod 256`, where `mod 256` means dividing by 256 and keeping the remainder.

Back to the original `inc`. Treating `x` and `y` as mathematical integers confined to 0 through 255, the three constraints below are all we need.

| Source | Constraint | Meaning |
|---|---|---|
| Precondition P | `x < 255` | which values the caller may pass in |
| Implementation relation R | `y = (x + 1) mod 256` | what the function actually returns for a given input |
| Postcondition Q | `y > x` | what property the promised return value must satisfy |

Why spell out the implementation and the promise separately? With input 100, a return of 200 still fits "greater than the input", but substitute it into the implementation relation and the equation fails. What verification must decide is whether the result the code actually computes keeps the promise.

## 2. Why Only the Postcondition Is Negated

A **solver** can decide whether a set of constraints can all hold at the same time. Hand it the three constraints unchanged and it readily finds one solution, say `x = 100`, `y = 101`. That only shows at least one legal call meets the requirement.

To catch a contract violation, the input still has to be legal and the return value still has to come from this code. The only thing that changes is the last condition: now the return value must be at most the input.

![Figure 1. The counterexample query generated from the contract and the implementation relation. The precondition and the implementation stay as they are, while the postcondition turns from y greater than x into y less than or equal to x; the type ranges of the input and the return value always apply.](/assets/img/verification-04-prove-you-cannot-be-wrong/fig-04-three-outcomes-en.png)

Drop the implementation relation and `x = 100`, `y = 0` instantly becomes a solution. It satisfies `x < 255` and `y ≤ x`, yet `inc(100)` can never compute 0.

Calling the three conditions P, R and Q, the original proof goal and the negated query sit side by side.

| Category | Formula | Reading |
|---|---|---|
| Proof goal | `∀x, y. (P ∧ R) ⇒ Q` | for every input and return value, whenever P and R hold, Q holds too |
| Counterexample query | `∃x, y. P ∧ R ∧ ¬Q` | some input and return value where P and R hold but Q fails |

`∀` and `∃` are quantifiers, meaning "for all" and "there exists". `∧` is "and" and `¬` is negation. `⇒` reads "if ... then ...", false only when the antecedent holds and the consequent fails.

The negation therefore targets the whole proof goal. After simplification, "for all" becomes "there exists", the assumptions survive, and only the conclusion Q keeps a negation sign in front of it.

Formulas of this kind describe properties at normal return. For functions with loops or recursion, termination still needs an argument of its own.

## 3. Proving "No Solution" Without Enumeration

With the precondition kept, `x ≤ 254`, so `x + 1 ≤ 255`: no wrap-around fires, and the implementation relation is simply `y = x + 1`. The counterexample demands `y ≤ x`; substituting gives `x + 1 ≤ x`, and subtracting leaves `1 ≤ 0`. The variable cancels in the subtraction, so the result has nothing to do with which value `x` takes.

Once `requires x < 255` is deleted, that step breaks, and the wrap-around has to be counted in. With the implementation relation written in full, the counterexample conditions are `y = (x + 1) mod 256` and `y ≤ x` holding at once. `x` is a `u8`, taking only the values 0 through 255: between 0 and 254, `(x + 1) mod 256` is `x + 1`, bigger than `x`, so the conditions fail; at `x = 255` the sum wraps to 0, and `0 ≤ 255` holds. That one counterexample is exactly the value the deleted precondition used to exclude.

![Figure 2. A counterexample must sit in the intersection of the legal inputs and the inputs that violate the postcondition. Each column is one input value; only 255 returns no more than its input. The original precondition excludes it, and dropping the precondition exposes the single counterexample.](/assets/img/verification-04-prove-you-cannot-be-wrong/fig-04-counterexample-set-en.png)

Verification tools never look at concrete values, because the wrap-around has an exact definition inside the formulas. Two common ways to avoid enumeration follow.

The first is the two-branch split from the example above: the condition `x < 255` splits the formula into two branches, and in each branch `mod` is replaced by an expression without a remainder — `x + 1` in one, the constant 0 in the other — leaving nothing but linear inequalities: one branch subtracts down to `1 ≤ 0`, and the other holds. The number of branches depends on how many wrap-arounds appear in the formulas, not on how many values the input can take.

The second way writes the wrap-around into the definition of the operation itself. `y = x + 1` is handled as `u8` addition, where 8-bit overflow is part of what addition means, and what must be decided is whether `x + 1 ≤ x` can hold under 8-bit unsigned ordering. The trick is to unroll the bit-vector operations into a gate circuit: an 8-bit adder chains eight one-bit full adders, each gate's output gets its own Boolean variable, a few clauses tie the outputs to the inputs, and the comparator is unrolled the same way. This whole procedure is called bit-blasting.

The decision runs over these clauses instead of trying values one at a time. Unit propagation pins down any clause with a single literal left; when the assignments collide, conflict analysis distills a learned clause back into the formula, ruling out a whole region of assignments at once. The work is therefore set by the formula's structure: a `u32` circuit is wider with more clauses, the rules stay the same, and 4 billion more values never turn into 4 billion trials. In the worst case the decision still costs exponential time, and the difficulty sits in the structure of the formula, not in the number of values. How bit-blasting unrolls and how fast its size grows, with gate-level code plus variable and clause counts, comes in the later chapter on bit-vector arithmetic; propagation and learning over clauses, with a full implementation, come in the later chapter on Boolean formulas.

Adding the negation of what you want to prove to the assumptions, then deriving a contradiction from them, is a long-standing idea in automated theorem proving. In 1965, J. A. Robinson organized the process of eliminating complementary literals and shortening clauses step by step into the **resolution principle**, and proved it refutation-complete for propositional logic: whenever a clause set is unsatisfiable, resolving repeatedly must eventually produce the empty clause. Modern verification tools still lean on the same idea; the algorithms differ in detail.

## 4. The Solver's Three Answers

Deciding whether a set of constraints can hold together is a **satisfiability** check. Here the question being checked is whether a counterexample exists, and that decides how each answer should be read.

| Answer | Meaning for the counterexample query | This example |
|---|---|---|
| `sat` | some values satisfy all the constraints | after dropping the precondition, `x = 255`, `y = 0` |
| `unsat` | no values satisfy all the constraints | with the precondition kept, no counterexample exists |
| `unknown` | the tool failed to decide | e.g. a timeout, which says nothing about the contract |

After a `sat` answer you can usually ask the solver for a **model** — here, one choice of `x` and `y` that makes every constraint true. When many solutions exist, the one returned need not be the smallest.

An `unsat` verdict can carry checkable evidence too: some solvers emit proofs that an independent checker can audit. Auditing the derivation still cannot tell us whether the constraints we submitted faithfully describe the original program.

## 5. Why the Tool Thinks the Return Value Could Be 255

Restore the precondition `x < 255` and consider two calls in a row.

```text
let y = inc(100)
let z = inc(y)
```

In a real run the first call returns 101, so the second argument is naturally 101 as well. The verification tool nevertheless warns that the second call's argument might be 255, outside the allowed range.

The input is plainly 100, so why would `inc(100)` possibly return 255?

Under modular verification the tool checks the caller against `inc`'s contract alone. The postcondition `result > x` promises only that the return value exceeds the input, so everything from 101 to 255 qualifies. The current implementation, however, only ever returns 101.

This 255 is a middle value the contract allows. What the warning says is: **from this contract alone, you cannot prove that the second argument is legal.**

Strengthen the postcondition to `result == x + 1`, verify that the implementation meets the new contract, and the tool can derive `y = 101` and prove that the second call satisfies its precondition.

The next article runs the query from Figure 1 in Z3. With an 8-bit bit-vector standing in for `x`, addition already computes mod 256, so `y` can be replaced by `x + 1` outright, and no separate modulo expression is needed.

## Further reading

- J. A. Robinson, [A Machine-Oriented Logic Based on the Resolution Principle](https://web.stanford.edu/class/linguist289/robinson65.pdf), 1965.
- The official Z3 guide, [Satisfiability and validity](https://microsoft.github.io/z3guide/programming/Z3%20Python/Introduction/#satisfiability-and-validity).
- [The SMT-LIB standard](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2025-04-09.pdf), covering the `check-sat`, `get-model` and `get-proof` commands.
