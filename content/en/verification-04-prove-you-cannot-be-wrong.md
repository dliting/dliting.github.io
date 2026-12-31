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

Treat `x` and `y` as mathematical integers, both confined to 0 through 255. Here `u8` addition is specified to wrap around on overflow, so 255 plus one gives 0, which is why the implementation relation is written in modulo form. The three constraints below then follow.

| Source | Constraint | Meaning |
|---|---|---|
| Precondition P | `x < 255` | which values the caller may pass in |
| Implementation relation R | `y = (x + 1) mod 256` | what the function actually returns for a given input |
| Postcondition Q | `y > x` | what property the promised return value must satisfy |

Why spell out the implementation and the promise separately? With input 100, a return of 200 still fits "greater than the input", but substitute it into the implementation relation and the equation fails. What verification must decide is whether the result the code actually computes keeps the promise.

## 2. Why Only the Postcondition Is Negated

The job of a **solver** is to decide whether a set of constraints can all hold at the same time, and what it answers is always an existence question: is there any combination of values that makes all these constraints true? Hand it the three constraints unchanged and it will hand back such a combination, say `x = 100`, `y = 101`; that only shows at least one legal call keeps the promise, while what must be proved is every call.

Checking inputs one by one cannot prove anything. `u8` has just 256 values, so a full pass is barely doable; switch to `u32` and there are over 4 billion, and one more parameter turns that into an astronomical number—besides, each check covers only a single point. Negation replaces the universal claim with an existence question, and every step is an elementary equivalence-preserving rewrite: the negation of an implication expands as `¬(A ⇒ B) ≡ A ∧ ¬B`, De Morgan's law moves the negation sign inside the parentheses, and quantifier duality swaps `¬∀` for `∃¬`. So "everything satisfies it" becomes "something fails to satisfy it", and the only question left is whether some legal input makes the return value break the promise; if no such value can be found, that amounts to every input satisfying it.

In the counterexample query, the input still has to be legal and the return value still comes from this code; the only change is the last condition: the return value may not exceed the input. If the precondition were negated along with everything else, the query would admit values where "the input itself is illegal"; those have nothing to do with the function's behavior, and even when they exist they prove no error. That situation belongs to the later chapter on false passes.

![Figure 1. The counterexample query generated from the contract and the implementation relation. The precondition and the implementation stay as they are, while the postcondition turns from y greater than x into y less than or equal to x; the type ranges of the input and the return value always apply.](/assets/img/verification-04-prove-you-cannot-be-wrong/fig-04-three-outcomes-en.png)

Drop the implementation relation and `x = 100`, `y = 0` instantly becomes a solution. It satisfies `x < 255` and `y ≤ x`, yet `inc(100)` can never compute 0.

Calling the three conditions P, R and Q, the original proof goal and the negated query sit side by side.

| Category | Formula | Reading |
|---|---|---|
| Proof goal | `∀x, y. (P ∧ R) ⇒ Q` | for every input and return value, whenever P and R hold, Q holds too |
| Counterexample query | `∃x, y. P ∧ R ∧ ¬Q` | some input and return value where P and R hold but Q fails |

`∀` is the universal quantifier, read as "for all"; `∃` is the existential quantifier, read as "there exists"; `∧`, `¬`, and `⇒` are conjunction, negation, and implication, keeping the usual readings from Boolean logic.

The negation acts on the whole goal; after simplification P and R are kept as they are, and only Q carries a negation sign. Formulas of this kind describe properties at normal return; for functions with loops or recursion, whether they must terminate still needs an argument of its own.

## 3. Deciding Satisfiability and Unsatisfiability Without Trying Values One by One

Deciding whether a counterexample exists does not mean walking through all 256 values of `x`. The semantics of wrap-around can be written into the formulas, or written into the definition of the operations, and these two choices give the two approaches below.

The precondition `x < 255` confines `x` to 0 through 254, so the largest `x + 1` can reach is 255: the `u8` bound is never crossed, and `mod 256` can be dropped. The counterexample demands a return value no greater than the input, that is `x + 1 ≤ x`; subtracting `x` from both sides leaves `1 ≤ 0`. This expression contains no `x` and cannot hold, so with the precondition kept no counterexample exists, and the answer is unsat.

Once `requires x < 255` is deleted, `mod` can no longer be dropped, and the counterexample conditions are `y = (x + 1) mod 256` and `y ≤ x` holding at once. Modulo only changes the result when `x + 1` crosses the upper bound, so there are just two branch points: `x < 255` and `x = 255`.

- `x < 255`: `mod` can be dropped, the condition is still `x + 1 ≤ x`, and this branch has no solution.
- `x = 255`: `(255 + 1) mod 256` gives 0, the condition is `0 ≤ 255`, which holds.

The only values that make the counterexample hold are `x = 255`, `y = 0`.

![Figure 2. A counterexample must sit in the intersection of the legal inputs and the inputs that violate the postcondition. Each column is one input value; only 255 returns no more than its input. The original precondition excludes it, and dropping the precondition exposes the single counterexample.](/assets/img/verification-04-prove-you-cannot-be-wrong/fig-04-counterexample-set-en.png)

The number of branches is set by the modulo constant and the type bound, not by how many values there are: switch to `u32` and there are still two branches. The tool replaces `mod` with two linear inequality branches and never visits the values 0 through 254.

The first approach writes the wrap-around into the formulas: every modulo is expanded at its branch point, and the formula turns into a set of linear-inequality branches, the number of branches growing with the number of wrap-arounds. The cost is that the tool must carry built-in case-splitting rules for `mod`.

The second approach writes the wrap-around into the definition of the operation: `y = x + 1` is handled directly as `u8` addition, where 8-bit overflow is part of what addition means, and what must be decided is whether `x + 1 ≤ x` can hold under 8-bit unsigned ordering. The concrete procedure is called bit-blasting: an 8-bit addition unrolls into eight one-bit full adders chained together, each full adder's output getting its own Boolean variable; each gate's truth table is then written as a set of clauses specifying how the inputs and outputs correspond; the comparator is unrolled bit by bit as well. The whole constraint thereby becomes a set of clauses over Boolean variables alone.

The value of this approach is that the tool needs no preset rule for each kind of arithmetic. Addition, multiplication, comparison — whatever the bit width — unroll into gate-level circuits, and the size grows with the bit width.

The decision runs over these clauses. Unit propagation handles any clause left with a single undetermined literal: that literal can only take the value that makes the clause true, and is settled; the assignment advances layer by layer, and once the current assignment makes every literal of some clause false, a conflict occurs. Conflict analysis distills a learned clause out of this conflict and adds it back to the formula; from then on, any assignment combination that falsifies that clause whole never needs to be entered again. What gets eliminated is a batch of assignment combinations, not a single integer, and the values `x` takes are never visited one at a time.

Switch to `u32`: the circuit gets wider and the clauses more numerous, the decision rules stay the same, and nothing starts trying values one at a time just because the count grows from 256 to 4.2 billion. In the worst case the decision is still exponential; the difficulty sits in the structure of the formulas, not in the number of values.

The gate-level code for bit-blasting, together with the variable and clause counts, appears in Part 11, Bit-Vector Arithmetic and Decidability; propagation and learning over clauses appear in Part 9, Writing Constraints as Conjunctive Normal Form.

Both approaches share one skeleton: reducing whether a counterexample exists to symbolic derivation over clauses. In 1965, J. A. Robinson organized the process of eliminating complementary literals and shortening clauses step by step into the **resolution principle**, and proved it refutation-complete for propositional logic: whenever a clause set is unsatisfiable, resolving repeatedly must eventually produce the empty clause. Modern tools differ in their concrete algorithms, but the idea all sits on this line.

## 4. The Solver's Three Answers

Deciding whether a set of constraints can hold together is a **satisfiability** check. Here the question being checked is whether a counterexample exists, and that decides how each answer should be read.

| Answer | Meaning for the counterexample query | This example |
|---|---|---|
| `sat` | some values satisfy all the constraints | after dropping the precondition, `x = 255`, `y = 0` |
| `unsat` | no values satisfy all the constraints | with the precondition kept, no counterexample exists |
| `unknown` | the solver failed to decide whether the constraints are satisfiable | e.g. a timeout, which says nothing about the contract |

After a `sat` answer you can usually ask the solver for a **model** — here, one choice of `x` and `y` that makes every constraint true. When many solutions exist, the tool only guarantees to give one; which one it hands back carries no promise.

An `unsat` verdict can carry checkable evidence too: some solvers emit proofs that an independent checker can audit. Auditing the derivation still cannot tell us whether the constraints we submitted faithfully describe the original program.

## 5. Why the Tool Thinks the Return Value Could Be 255

Restore the precondition, and in the two calls in a row below the tool still considers the second call's argument could be 255. The reason lies not in the implementation but in the strength of the contract.

```text
let y = inc(100)
let z = inc(y)
```

In a real run the first call returns 101, so the second argument is naturally 101 as well. The verification tool nevertheless considers that the second call's argument might be 255, which fails the precondition.

The input is plainly 100, so why would `inc(100)` possibly return 255?

Under modular verification the tool checks the caller against `inc`'s contract alone. The postcondition `result > x` promises only that the return value exceeds the input, so everything from 101 to 255 qualifies. The current implementation, however, only ever returns 101.

This 255 is a return value the contract allows, not the same thing as the counterexample in section 3: that one asked whether the implementation keeps its promise, while this one asks what the contract itself allows. What the warning says is: **from this contract alone, you cannot prove that the second argument is legal.**

Strengthen the postcondition to `result == x + 1`, verify that the implementation meets the new contract, and the tool can derive `y = 101` and prove that the second call satisfies its precondition.

## 6. Closing

This article did one methodological thing: it rewrote "holds for all inputs" as "a counterexample exists". Checking thus changes from point-by-point to a single decision; the decision answers in three ways — sat, unsat, and unknown — whose meanings section 4 already covered. How the decision procedure drives itself internally was only touched on in section 3, and the details are left to the two later chapters. The next article runs this query with a concrete tool: with an 8-bit bit-vector standing in for `x`, addition already computes mod 256, so replacing `y` with `x + 1` is enough, and no separate modulo expression is needed.

## Further reading

- J. A. Robinson, [A Machine-Oriented Logic Based on the Resolution Principle](https://web.stanford.edu/class/linguist289/robinson65.pdf), 1965.
- D. Kroening and O. Strichman, [Decision Procedures: An Algorithmic Point of View](https://doi.org/10.1007/978-3-662-50497-0), Springer, 2016.
- The official Z3 guide, [Satisfiability and validity](https://microsoft.github.io/z3guide/programming/Z3%20Python/Introduction/#satisfiability-and-validity).
- [The SMT-LIB standard](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2025-04-09.pdf), covering the `check-sat`, `get-model` and `get-proof` commands.
