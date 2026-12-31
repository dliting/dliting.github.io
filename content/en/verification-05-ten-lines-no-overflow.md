---
slug: verification-05-ten-lines-no-overflow
title: "Foundations of Program Verification (Part 5): Verifying a Function with a Few Lines of Code"
date: 2026-12-31
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173319434
  date: 2026-12-31
translated: 2026-12-31
---
Add one to an 8-bit unsigned integer — is the result always bigger than the input? With input 254, the result is 255. With input 255, if only the low 8 bits are kept, the result wraps around to 0.

Restrict the input to 0 through 254, and can a computer be made to prove the result is always bigger? This part hands the question to Z3 with a few lines of Python, then runs two controlled experiments. With the restriction gone, Z3 finds the counterexample 255. With the restriction restored but a single comparison operator changed, it answers 127 instead.

## 1. From the Function to the Counterexample Query

This part reuses the increment function `inc` from the previous part. The pseudocode below marks `u8` as an 8-bit unsigned integer whose addition wraps modulo 256.

```text
fn inc(x: u8) -> u8
  requires x < 255
  ensures  result > x
{
  return x + 1
}
```

`requires` limits which values the caller may pass in; `ensures` states what must hold when the function returns. To find a counterexample, the input must satisfy the precondition while the computed result violates the postcondition.

Let `y` stand for the return value. Writing the implementation into the query as well, a counterexample must satisfy the three conditions below.

```text
x < 255        the input is legal
y = x + 1      the return value follows 8-bit addition
y ≤ x          the return value is not greater than the input
```

Z3 is an SMT solver (satisfiability modulo theories) developed at Microsoft Research. We can give variables their types and the rules of the operations, then ask it whether a set of conditions can hold at the same time. Before running the examples, install Z3Py, Z3's Python interface.

```text
python -m pip install z3-solver
```

In the program below, `ULT` and `ULE` mean "less than" and "less or equal" with unsigned comparison.

```python
from z3 import BitVec, Solver, ULT, ULE

x = BitVec("x", 8)       # declare an 8-bit input, no concrete value yet
y = x + 1                # the return value keeps the low 8 bits of the sum
s = Solver()
s.add(ULT(x, 255))       # legal input: unsigned compare, x < 255
s.add(ULE(y, x))         # counterexample condition: return not greater than input
print(s.check())
```

Run on Python 3.13 with z3-solver 5.5.0, the output is as follows.

```text
unsat
```

`unsat` is short for unsatisfiable. No legal input makes the return value less than or equal to the input. So under the premise `x < 255`, the return value of `inc` is always greater than `x`. For this increment function, that also means the addition never wraps.

![Figure 1. The input type sets the addition width, and the function body gives the return-value expression. The precondition and the negated postcondition go to Z3 together, asking whether a counterexample exists.](/assets/img/verification-05-ten-lines-no-overflow/fig-05-three-steps-en.png)

## 2. How Python Hands the Addition to Z3

Three conditions are listed above, yet the program calls `s.add` only twice. Where did the implementation `y = x + 1` go?

In an ordinary Python program, if `x = 100`, executing `y = x + 1` computes 101. The `x` above, however, is a **symbolic variable**. `BitVec("x", 8)` creates a bit-vector named `x`, 8 bits wide, without assigning any concrete number to it.

Without calling the solver yet, we can look at what sits inside `y`.

```python
from z3 import BitVec

x = BitVec("x", 8)
y = x + 1
print(y)                 # look at the expression
print(y.sexpr())         # look at the operator and its two operands
```

```text
x + 1
(bvadd x #x01)
```

Z3Py rides on Python's operator overloading: executing `x + 1` builds an expression tree. The second line prints that tree in parenthesized form. The root `bvadd` is bit-vector addition; its two children are the variable `x` and the constant `#x01`. The `#x` here is the hexadecimal prefix, and the two hex digits `01` after it take exactly 8 bits.

The `y` here is just the name Python gives to that expression tree. So the condition `s.add(ULE(y, x))` hands to Z3 is exactly `ULE(x + 1, x)` — the implementation is already inside the condition.

The script only describes what a counterexample must satisfy; no loop tries the inputs one by one. How Z3 searches and reasons internally cannot be told from these few lines alone.

## 3. Remove the Precondition

Now allow `x` to take all 256 values, still checking whether the result of adding one is bigger.

```python
from z3 import BitVec, Solver, ULE, sat

x = BitVec("x", 8)
s = Solver()
s.add(ULE(x + 1, x))     # no restriction on the input range anymore
answer = s.check()
print(answer)
if answer == sat:        # read the model only after a solution is confirmed
    print(s.model())
```

```text
sat
[x = 255]
```

`sat` means satisfiable. `check()` gives the verdict; `model()` fetches an assignment under which the constraints hold, called a **model**. When the solver cannot reach a verdict it may also return `unknown`, which is why the program reads the model only after confirming a solution.

Substitute 255 back into the function: 255 plus one gives 256, and keeping only the low 8 bits turns it into 0, which indeed satisfies `0 ≤ 255`. Every other input, when incremented, stays unwrapped, so 255 is the only counterexample of this query. It is also the input the original contract explicitly excludes, so it says nothing against the original contract.

## 4. Why the Counterexample Became 127

Now restore the precondition `x < 255`. Since `ULE(y, x)` means less or equal, can it simply be written `y <= x`? The two queries below differ in exactly this one spot.

```python
from z3 import BitVec, Solver, ULT, ULE, sat

x = BitVec("x", 8)
y = x + 1
for condition in (ULE(y, x), y <= x):
    s = Solver()         # separate queries, so the two conditions do not interfere
    s.add(ULT(x, 255))   # both queries use exactly the same premise
    s.add(condition)
    answer = s.check()
    print(condition, answer)
    if answer == sat:
        print(s.model())
```

```text
ULE(x + 1, x) unsat
x + 1 <= x sat
[x = 127]
```

127 plus one is plainly 128 — how can it be less than or equal to 127? Looking at the eight bits before and after the addition makes it clear.

| Bit pattern | Read as unsigned | Read as two's complement |
|---|---:|---:|
| `01111111` | 127 | 127 |
| `10000000` | 128 | −128 |

Both computations produce the bit pattern `10000000`. A bit vector only fixes the width; the comparison decides how those bits are read. `ULE` asks whether `128 ≤ 127`, which is false. Z3Py's `<=` on bit vectors is signed comparison, so it asks whether `−128 ≤ 127`, which is true.

So 127 really does satisfy the constraints of the second query. But the function's contract calls for unsigned comparison, and `inc(127)` returning 128 fully honors the contract. **Change one comparison operator, and the property the script checks is a different one.**

## 5. One Shared Premise, Two Properties Verified Separately

Suppose the caller reserves 255 as an error code, and requires that `inc`, when returning normally, never hands back 255. The two properties to verify now both take `x < 255` as their premise.

| Property to verify | Counterexample searched for | Query result |
|---|---|---|
| return value greater than input | `y ≤ x`, unsigned compare | no counterexample |
| return value never 255 | `y = 255` | counterexample at `x = 254` |

254 is a legal input, and adding one gives exactly 255. This example shows that even with the addition guaranteed not to wrap, the function can still return the value the caller reserved as an error code.

One option is to create a fresh solver for each query, as in the previous section. Another is to keep the shared premise in place, temporarily add one counterexample condition, and withdraw it once the query is done. The latter uses Z3's stack of constraints. `push()` opens a new level, and conditions added afterwards live in that level; `pop()` cancels the level, leaving earlier conditions in force.

```python
from z3 import BitVec, Solver, ULT, ULE, sat

x = BitVec("x", 8)
y = x + 1
s = Solver()
s.add(ULT(x, 255))          # the premise shared by both queries
print("premise", s.check())

s.push()                    # temporarily add property 1's counterexample condition
s.add(ULE(y, x))
print("property 1 counterexample", s.check())
s.pop()                     # withdraw that condition, keep the premise

s.push()
s.add(y == 255)             # property 2 requires the return value to differ from 255
answer = s.check()
print("property 2 counterexample", answer)
if answer == sat:
    print(s.model())
s.pop()
```

```text
premise sat
property 1 counterexample unsat
property 2 counterexample sat
[x = 254]
```

The first line checks the premise on its own, confirming that legal inputs exist. Then the two properties are checked separately: the first has no counterexample, and the second's counterexample is 254, matching the hand calculation.

### What If One pop() Is Skipped

Comment out the first `s.pop()` in the program and run it again.

```text
premise sat
property 1 counterexample unsat
property 2 counterexample unsat
```

When `push()` is called the second time, the previous level's condition is still in force. The last query then demands `x < 255`, `y ≤ x`, and `y = 255` all at once. The latter two require `x ≥ 255`, contradicting the premise.

![Figure 2. With the first pop done, the second query only has to satisfy the shared premise plus a return value of 255. With the pop skipped, the return value must also be no greater than the input, and the query has no solution.](/assets/img/verification-05-ten-lines-no-overflow/fig-05-query-stack-en.png)

In a longer script, when an `unsat` shows up unexpectedly, add a `print(s.assertions())` before the corresponding `check()` to see every constraint still in force at that moment. In this example, the leftover `ULE(x + 1, x)` would show up in the list directly.

## 6. Where Z3 Came From

In 2006, Leonardo de Moura and Nikolaj Bjørner at Microsoft Research began developing Z3. According to Microsoft Research's [early materials](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/07/z3-1.pdf), the first release in 2007 already supported bit vectors together with the `push` and `pop` used above. Among the earliest tools built on it were Spec#, Boogie, and SAGE.

These tools all faced one shared problem. A piece of code may mix integer arithmetic with array accesses and branch decisions. To verify that one array access is safe, you need to know under which conditions the program arrives there, and to compute whether the index falls inside the allowed range. Z3 can handle such interrelated conditions within a single query.

The body of `inc` is a single line, so writing it by hand as `x + 1` is easy. Once functions grow longer, translating line by line invites omissions. The [Dafny verifier](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/12/krml221.pdf) adopts a division of labor: it translates the program and its specifications into the intermediate language Boogie, from which the Boogie tool generates verification conditions and hands them to Z3.

## 7. What These Few Lines Proved

The opening script proved one concrete conclusion: under the rules of 8-bit addition and unsigned comparison, whenever the input is below 255, the result of adding one is greater than the input.

Z3 received only the constraints we wrote. Swap unsigned comparison for signed, and 127 becomes the counterexample of a different property. Skip one `pop()`, and the 254 that should have been found is excluded by the leftover condition.

So when reviewing a verification script, look past the output of `check()`: check whether the input range, the implementation, and the counterexample condition faithfully express the original question. As for what can still be concluded when the solver answers `unknown`, the next part takes that up.

## Further reading

- L. de Moura and N. Bjørner, [Z3: An Efficient SMT Solver](https://doi.org/10.1007/978-3-540-78800-3_24), TACAS 2008.
- [The official Z3Py guide](https://microsoft.github.io/z3guide/programming/Z3%20Python/Introduction/), with examples on solvers, models, and machine arithmetic to read alongside.
