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

This example has only 256 possible inputs, so trying them one by one is easy enough. But the contradiction is already visible in the constraints themselves.

From `x < 255`, `x` is at most 254, so adding one never wraps. The implementation relation simplifies to `y = x + 1`. Substitute it into the required `y ≤ x` and you get `x + 1 ≤ x`. No integer can satisfy that.

Nowhere did this derivation pick a concrete input. A solver reaches the same unsat verdict on these constraints; which algorithm it uses may differ.

Now delete only `requires x < 255`. Which step of the derivation breaks?

With 255 allowed as an input, `x + 1` may leave the 8-bit unsigned range. Keep the modulo and feed in 255: `y = 0`, which satisfies `y ≤ x` exactly.

![Figure 2. A counterexample must sit in the intersection of the legal inputs and the inputs that violate the postcondition. Each column is one input value; only 255 returns no more than its input. The original precondition excludes it, and dropping the precondition exposes the single counterexample.](/assets/img/verification-04-prove-you-cannot-be-wrong/fig-04-counterexample-set-en.png)

Enumerating all 256 inputs in Python checks the two intersections in the figure. Each pair records an input and its return value.

```python
def inc(x):
    return (x + 1) % 256

failures = [(x, inc(x)) for x in range(256) if inc(x) <= x]
print([(x, y) for x, y in failures if x < 255])
print(failures)
```

```text
[]
[(255, 0)]
```

Adding the negation of what you want to prove to the assumptions, then deriving a contradiction from them, is a long-standing idea in automated theorem proving. In 1965 J. A. Robinson introduced the **resolution principle**, showing how a machine can derive contradictions by rule. Modern verification tools still lean on the same idea; the algorithms differ in detail.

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
