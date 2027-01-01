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
Hand the same counterexample query to Z3 with a time limit of one millisecond per run. Out of 20 runs, 16 return `unsat` and 4 time out. Can the conclusion from those 16 runs be trusted?

This part keeps the 8-bit unsigned increment example. First we look at whether timeouts affect conclusions that have already been reached; then we turn to a subtler case that is easier to miss. Even when every run answers `unsat`, a verification script can still miss the inputs where errors are most likely.

## 1. One Question, Two Kinds of Answer

Suppose `x` is an 8-bit unsigned integer and addition keeps only the low 8 bits. To verify that adding 1 never wraps when `x < 255`, we can ask the opposite question: is there an input below 255 whose value after adding 1 comes out less than or equal to the original?

The program below makes one query with no time limit, then runs the same query 20 times under a limit. `ULT` and `ULE` compare as unsigned: "less than" and "less than or equal". Install `z3-solver` before running.

```python
from collections import Counter
from z3 import BitVec, Solver, ULT, ULE, unknown

x = BitVec("x", 8)  # addition keeps only the low 8 bits

def check(ms=None):
    s = Solver()  # every query starts from the same initial state
    if ms is not None:
        s.set(timeout=ms)  # time limit for one solve, in milliseconds
    s.add(ULT(x, 255))    # premise: x < 255
    s.add(ULE(x + 1, x))  # counterexample: adding 1 does not increase the value
    result = s.check()
    if result == unknown:
        return f"unknown ({s.reason_unknown()})"
    return str(result)

print(check())  # no time limit, as a control
# 1 millisecond per run, count the outcomes
print(Counter(check(1) for _ in range(20)))
```

One measured run (Python 3.13, z3-solver 5.5.0) produced the following.

```text
unsat
Counter({'unsat': 16, 'unknown (timeout)': 4})
```

With no time limit, Z3 returns `unsat`: no input satisfies all the constraints. Under the limit, 16 runs reach the same conclusion and the other 4 return `unknown`. Calling `s.reason_unknown()` shows the reason is `timeout` — the solver ran out of time.

![Figure 1. The four timeouts gave no decision; the other 16 runs agree with the unlimited query.](/assets/img/verification-06-when-solver-says-unknown/fig-06-three-valued-en.png)

On a re-run the counts may differ, and it may even happen that all runs finish or all time out. This example can be checked directly: the largest legal input is 254, adding 1 gives at most 255, and no wrap occurs. **A timeout only says this run did not finish the decision; it does not overturn the conclusions the other runs reached.**

A contradiction appears only when the same query returns `unsat` one time and `sat` another. `sat` means some value satisfies all the constraints. Should that happen, first check that the two submissions used exactly the same formula, variable types, and premises.

## 2. Does Removing the Time Limit Guarantee an Answer?

For the 8-bit increment, even plain enumeration need only check 256 values. Switch to mathematical integers with no bound, and that method stops working.

For instance, to verify that `x + 1 > x` holds for every integer `x`, substituting values one by one never finishes. But subtract `x` from both sides of the inequality and only `1 > 0` is left — settled at once.

So when one method cannot produce an answer, another may settle it quickly. When a solver handles formulas with quantifiers like "for all", it may reason over only a selection of values. If that information does not settle the formula and the available methods cannot continue, the solver may return `unknown` before the time limit runs out. Merely extending the limit may not help.

If algorithms keep improving, can every problem eventually get an answer?

In 1900, Hilbert asked, in his tenth problem, whether an algorithm exists that decides, in finite time, whether an arbitrary integer-coefficient polynomial equation has integer solutions.

In 1970, building on the work of Martin Davis, Hilary Putnam and Julia Robinson, Yuri Matiyasevich proved that no such universal algorithm exists. In the terminology of computability theory, such problems are **undecidable**.

A particular equation in the class, though, may be easy to decide. `x² + y² = 3` has no integer solutions: the square of an even number leaves remainder 0 when divided by 4, the square of an odd number leaves 1, so `x² + y²` can only leave 0, 1, or 2 when divided by 4 — never 3.

So one timeout cannot show that a class of problems is undecidable. Conversely, knowing that a class of problems is undecidable says nothing about why one particular query timed out.

## 3. What Two unsat Answers Actually Prove

Suppose a function's entry requires `x < 255`, yet the function contains a branch that handles exactly 255. Look at the pseudocode below. Addition still keeps only the low 8 bits, and all comparisons are unsigned.

```text
requires x < 255

if (x == 255) {
    assert(x + 1 > x)
}
```

Substitute 255 into the assertion: adding 1 gives 0, and the assertion fails. Why can a verification tool still prove that this assertion never fails?

Splitting the problem into two queries makes it clear. First check the premise alone: does any input reach the assertion? Then add `x + 1 ≤ x`: among the inputs that can reach it, is there a counterexample?

The code below checks whether `x + 1 > x` holds at the function entry, inside the branch, and with the entry restriction removed. `And` requires both conditions to hold, and `UGE` compares as unsigned: "greater than or equal".

```python
from z3 import And, BitVec, Solver, ULT, ULE, UGE, sat

x = BitVec("x", 8)

def inspect(name, condition):
    s = Solver()
    s.add(condition)
    reachable = s.check()  # premise alone: can the assertion be reached?
    s.add(ULE(x + 1, x))
    failure = s.check()    # premise kept: can the assertion fail?
    print(name, "premise", reachable, "counterexample", failure)
    if failure == sat:
        print(s.model())   # read an input only when a counterexample is found

allowed = ULT(x, 255)      # compare as unsigned, x < 255
inspect("entry", allowed)
inspect("branch", And(allowed, x == 255))
inspect("all inputs", UGE(x, 0))  # compare as unsigned, x >= 0
```

```text
entry premise sat counterexample unsat
branch premise unsat counterexample unsat
all inputs premise sat counterexample sat
[x = 255]
```

| Where the assertion is checked | Inputs that can reach it | Any counterexample |
|---|---|---|
| function entry, requiring `x < 255` | 0 through 254 | no |
| inside the branch, also requiring `x == 255` | none | no |
| entry restriction removed, all inputs allowed | 0 through 255 | yes, `x = 255` |

The first two rows both return `unsat` for the counterexample query, for different reasons. The first says every input from 0 through 254 becomes larger after adding 1. In the second, `x` cannot be both below 255 and equal to 255, so no input can even reach the assertion. Replace the assertion with `assert false`, and no execution triggers a failure. This is **vacuous truth**.

If the branch was never supposed to execute, proving it unreachable is valuable. If we want to know whether adding 1 can handle 255, the second row does not answer that question. The third row allows all inputs, and Z3 immediately finds the counterexample 255.

## 4. The Premise Is Satisfiable, So Why Was the Error Missed?

The `UGE(x, 0)` above allows all 256 inputs. Replace it with `x >= 0`, which looks like it means the same thing — can 255 still be found? Append this call to the end of the previous snippet.

```python
# keep the counterexample condition, change only the comparison in the premise
inspect("signed compare", x >= 0)
```

```text
signed compare premise sat counterexample unsat
```

The premise is still satisfiable, yet the counterexample has vanished.

A bit vector holds a string of bits, and the comparison decides how to read them. Z3's Python interface treats `>=` on bit vectors as a signed comparison. Every value whose top bit is 1 counts as negative, so `x >= 0` keeps only the unsigned values 0 through 127.

For example, `11111111` reads as 255 unsigned but as −1 signed. 255 is greater than or equal to 0, while −1 is less than 0. The same bits are simply excluded by the second spelling.

![Figure 2. Both premises are satisfiable, yet the input ranges they cover differ by half.](/assets/img/verification-06-when-solver-says-unknown/fig-06-verification-scope-en.png)

To check every input, call `inspect("all inputs", True)` directly. `BitVec("x", 8)` already fixes the width, so no extra range condition is needed.

Some solvers can output unsatisfiability proofs for an independent checker to audit. Even if the checker confirms the derivation is perfectly sound, it cannot notice the misused comparison here, because those 128 inputs were excluded before the query was submitted.

## 5. How to Handle Verification Results

In the `inspect` output, `premise sat` says some input can reach the assertion, while `counterexample sat` means some input can make the assertion fail. When recording a solver's result, also record which question it answered.

For counterexample queries, treat the three answers as follows.

| Solver result | What to check next |
|---|---|
| `sat` | read the model, telling external inputs apart from intermediate values; run the program on the actual inputs and check whether the execution matches the model |
| `unsat` | confirm the premise is satisfiable, then test with boundary values whether the constraints excluded inputs that should have been covered |
| `unknown` | record why nothing was decided; if it is a timeout, retry with a relaxed limit; when rewriting constraints, check they still cover the original question |

Wired into an automated build, the script should judge the return value of `check()` directly. If it fails only when it finds a counterexample and exits normally after a timeout, the pipeline may show an unfinished check as passed. And if a release gate demands that some property be proven, `unknown` must not pass it.

Back to the opening: four timeouts do not weaken the `unsat` that the other 16 runs obtained. But to catch the miswritten `x >= 0` from section 4, re-solving the same formula accomplishes nothing. The more useful question is direct: does the premise allow the input 255?

```python
from z3 import BitVec, Solver, UGE

x = BitVec("x", 8)
for condition in (UGE(x, 0), x >= 0):
    s = Solver()
    s.add(condition, x == 255)  # check only whether the premise allows 255
    print(condition, s.check())
```

```text
UGE(x, 0) sat
x >= 0 unsat
```

This time the `unsat` exposes exactly the problem: 255, which the requirement demands we check, cannot enter the range fixed by the second premise at all.

The next part starts from a set of simple inequalities and shows how the solver derives unsatisfiability from contradictions among a few conditions.

## Further reading

- [The official Z3 guide: bit vectors and signed/unsigned arithmetic](https://microsoft.github.io/z3guide/programming/Z3%20Python/Introduction/#machine-arithmetic).
- [The Z3 Python interface: Solver](https://z3prover.github.io/api/html/classz3py_1_1_solver.html), covering `check()`, `model()` and `reason_unknown()`.
- Bjorn Poonen, [Hilbert's Tenth Problem](https://math.mit.edu/~poonen/slides/h10.pdf), on Hilbert's tenth problem and its history.
