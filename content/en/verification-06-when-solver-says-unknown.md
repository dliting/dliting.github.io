---
slug: verification-06-when-solver-says-unknown
title: "Foundations of Program Verification (Part 6): How to Judge Whether a Verification Result Is Trustworthy"
date: 2027-01-01
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173358082
  date: 2027-01-01
translated: 2027-01-01
---
Hand the same verification condition to Z3 twenty times: eighteen runs time out, while the other two return a definite answer. Can those two answers be trusted?

Using an 8-bit increment as the example, this part first looks at how a time limit affects solving, then compares several queries that all return `unsat`. Some of them prove the property we wanted to verify; others never even reach the inputs where errors are most likely.

## 1. One Question, Two Kinds of Answer

Suppose `x` is an 8-bit unsigned integer and addition wraps on overflow. To prove that incrementing never wraps when `x < 255`, we can submit a counterexample query to the solver: is there any input below 255 whose incremented value comes out less than or equal to the original?

Running the code below in Python requires `z3-solver`. `ULT` and `ULE` are unsigned less-than and less-or-equal. The first query sets no time limit; the next twenty each get one millisecond, and each builds a fresh solver.

```python
from collections import Counter
from z3 import BitVec, Solver, ULT, ULE, unknown

x = BitVec("x", 8)
bad = ULE(x + 1, x)

def check(limit_ms):
    s = Solver()
    if limit_ms is not None:
        s.set(timeout=limit_ms)
    s.add(ULT(x, 255), bad)
    r = s.check()
    if r == unknown:
        return f"unknown ({s.reason_unknown()})"
    return str(r)

print(check(None))
print(Counter(check(1) for _ in range(20)))
```

One measured run (Python 3.13, z3-solver 5.5.0) produced the following.

```text
unsat
Counter({'unknown (timeout)': 18, 'unsat': 2})
```

With no time limit, Z3 returns `unsat`: no input satisfies all the constraints. Under the limit, two runs still reach that answer; the other eighteen return `unknown`. The reason reported by `s.reason_unknown()` is `timeout` — the solver ran out of time.

Re-running this script on the same machine may give 12 timeouts and 8 `unsat` out of twenty. A reader may also see all runs finish, or all time out. The property itself, though, can be checked directly. The largest input is 254, adding one gives at most 255, and no wrap occurs. **The time limit affects whether this particular run finishes the decision; the truth of the claim itself is untouched.**

![Figure 1. One counterexample query: without a time limit the answer is unsat. Across 20 measured runs at a 1-millisecond limit, 2 returned unsat and 18 timed out undecided.](/assets/img/verification-06-when-solver-says-unknown/fig-06-three-valued-en.png)

If the same query returned `unsat` once and `sat` another time, that would be a genuine contradiction. `sat` means some assignment satisfies all the constraints, and it excludes `unsat`. Should that ever happen, first check that the two submissions used exactly the same formula, variable types, and premises.

## 2. Does Removing the Time Limit Guarantee an Answer?

For the 8-bit increment, even with nothing better, enumerating all 256 values settles the question. Switch to mathematical integers with no bounds, and enumeration stops working.

For instance, to learn whether an equation holds for all integers, substituting values one by one can stop as soon as a counterexample appears. But if the equation truly always holds, that search never ends. Switching to algebraic derivation may then prove it in a few steps.

When a solver handles formulas with quantifiers like "for all", it may also reason over only a selection of values. When that information does not settle the formula and the available methods cannot continue, the tool may return `unknown` before the time limit runs out. Such a method has no completeness guarantee for the formulas it handles, and a longer time limit may not help.

If algorithms keep improving, can every problem eventually get an answer?

In 1900, Hilbert asked, in his tenth problem, whether an algorithm exists that decides, in finite time, whether an arbitrary integer-coefficient polynomial equation has integer solutions.

In 1970, building on the work of Martin Davis, Hilary Putnam and Julia Robinson, Yuri Matiyasevich proved that no such universal algorithm exists. In the terminology of computability theory, the problem is **undecidable**.

What is undecidable here is a whole class of problems. An equation like `x² + y² = 3` belongs to the class, yet it is easy to see it has no integer solutions: the square of an even number leaves remainder 0 when divided by 4, the square of an odd number leaves 1, so a sum of two squares can only leave 0, 1, or 2 — never 3.

So one timeout says only that this run did not finish within the limit. A different reasoning method might answer quickly. Conversely, knowing that a class of problems is undecidable says nothing about why one particular query timed out.

## 3. What Two unsat Answers Actually Prove

Suppose a function's entry requires `x < 255`, and inside there is a branch that executes only when `x == 255`. The branch contains an assertion requiring that the incremented unsigned value exceed the original. The tool can prove this assertion never fails. Yet 255 plus one visibly wraps to 0 — how did the proof pass?

Split the verification into two queries and the reason is clear. The first submits only the premises that must hold when execution reaches this point, and checks whether any such input exists. The second keeps those premises and adds the assertion-negating condition, checking whether a counterexample exists among them.

```python
from z3 import BitVec, Solver, ULT, ULE, And, sat, unknown

x = BitVec("x", 8)
bad = ULE(x + 1, x)

def inspect(pre):
    s = Solver()
    s.add(pre)
    first = s.check()
    if first == unknown:
        print("precondition:", s.reason_unknown())
        return
    s.add(bad)
    second = s.check()
    if second == sat:
        print(first, second, s.model())
    elif second == unknown:
        print(first, second, s.reason_unknown())
    else:
        print(first, second)

inspect(ULT(x, 255))
inspect(And(ULT(x, 255), x == 255))
inspect(ULE(x, 255))
```

Running this code gives the following results for the three premises.

```text
sat unsat
unsat unsat
sat sat [x = 255]
```

| Premise at the assertion | Is the premise satisfiable | Any counterexample |
|---|---|---|
| `x < 255` | yes, 0 through 254 | no |
| `x < 255` and `x == 255` | no | no |
| `x ≤ 255` | yes, 0 through 255 | yes, `x = 255` |

In the first row, `unsat` shows that the 255 inputs from 0 through 254 never trigger the failing assertion. In the second row, no legal input can even enter the branch. Replace the in-branch assertion with `assert false` and the counterexample query still has no solution. This is **vacuous truth**.

The third row relaxes the premise, 255 becomes a legal input, and the solver finds the counterexample. If we had meant to verify the branch that handles 255, the second row's premise check warns us that the entry condition excludes the case we wanted to examine. And if that branch was never supposed to execute, then proving it unreachable is itself valuable.

## 4. The Premise Is Satisfiable, So Why Was the Error Missed?

The third row's `ULE(x, 255)` admits all 256 inputs. Since unsigned integers are never below 0, replacing the premise with `x >= 0` should still find the same counterexample, right? Append this one line to the end of the previous snippet and look at the new output.

```python
inspect(x >= 0)
```

```text
sat unsat
```

Inputs satisfying the premise do exist, yet the counterexample vanished.

The cause lies in how Z3 compares bit vectors. A bit vector holds a string of binary digits; whether they are read as signed or unsigned is decided by the comparison operator. Z3's Python interface reads `x >= 0` as a signed comparison. In an 8-bit vector, every value whose top bit is 1 is treated as negative, and the premise keeps only the unsigned values 0 through 127.

For example, the binary pattern `11111111` reads as 255 unsigned but as −1 signed. That is exactly the value `x >= 0` shuts out.

![Figure 2. The intent was to check all inputs 0 to 255, but a signed comparison selects only 0 to 127, missing 255 — the one input whose increment wraps.](/assets/img/verification-06-when-solver-says-unknown/fig-06-verification-scope-en.png)

To check all 256 values, use `inspect(True)` directly — `BitVec("x", 8)` already fixes the width. The output then returns to `sat sat [x = 255]`.

A verification report passes through at least three steps from requirements to conclusion: fix the property and its scope, translate the program's behavior and those requirements into constraints, then let the solver decide whether the constraints are satisfiable. Each step can introduce a bias.

Some solvers can output unsatisfiability proofs for an independent checker to audit — the last step. Even if the checker confirms that the derivation is perfectly sound, it cannot notice the misused comparison here, because those 128 inputs were excluded before the query was ever submitted.

## 5. How to Handle Verification Results

In the `inspect` output, the first column's `sat` says the premise is satisfiable, while the second column's `sat` means a value violating the property was found. When recording a solver's result, also record which question it answered.

To wire counterexample queries into an automated build, treat the three answers as follows.

| Solver result | What to check next |
|---|---|
| `sat` | read the model, tell external inputs apart from intermediate values; run the program on the actual inputs and check whether the execution matches the model |
| `unsat` | confirm the premise is satisfiable, then test with boundary values whether the constraints exclude inputs that should have been covered |
| `unknown` | record the reason; if it is a timeout, retry with a relaxed limit; when rewriting constraints, check they still cover the original question |

Comparing the return value of `check()` in code is more reliable than grepping for `"unsat"` in logs — logs may mix the output of several queries. Even with a single query, if the script only fails when it finds a counterexample and exits normally on timeout, the pipeline may show an unfinished check as passed.

If a release gate demands that some property be proven, `unknown` must not pass it. It means the proof is unfinished; whether the code has an error remains unanswered. Keep the actual query, the solver version, the resource limits, and the running time, so that later you can tell whether the formula changed or the same formula simply did not finish that time.

Back to the opening: eighteen timeouts do not weaken the `unsat` that the other two runs obtained. But to catch the miswritten `x >= 0` from section 4, re-solving the same formula accomplishes nothing. The more useful move is to check directly whether boundary values pass the premise.

```python
from z3 import BitVec, Solver, ULE

x = BitVec("x", 8)
for pre in (ULE(x, 255), x >= 0):
    s = Solver()
    s.add(pre, x == 255)
    print(s.check())
```

```text
sat
unsat
```

This time the `unsat` exposes exactly the problem: 255, which the requirement demands to check, cannot even enter the range fixed by the second premise.

The next part starts from a set of simple inequalities and shows how the solver derives unsatisfiability from contradictions among a few conditions.

## Further reading

- [The official Z3 guide: bit vectors and signed/unsigned arithmetic](https://microsoft.github.io/z3guide/programming/Z3%20Python/Introduction/#machine-arithmetic).
- [The Z3 Python interface: Solver](https://z3prover.github.io/api/html/classz3py_1_1_solver.html), covering `check()`, `model()` and `reason_unknown()`.
- Bjorn Poonen, [Hilbert's Tenth Problem](https://math.mit.edu/~poonen/slides/h10.pdf), on Hilbert's tenth problem and its history.
