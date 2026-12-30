---
slug: verification-05-ten-lines-no-overflow
title: "Foundations of Program Verification (Part 5): What a Minimal Verification Script Can and Cannot Prove"
date: 2026-12-31
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173319434
  date: 2026-12-31
translated: 2026-12-31
---

The previous part turned "the property holds for every input" into the equivalent statement "no input can be found that violates the property". This part hands that judgement to a tool and lets it run.

In under ten lines of code we will verify that a function never overflows on any legal input. The method is to write "no legal input overflows" as a single statement and hand it to Z3 to decide. Nowhere in the process does anything enumerate values.

Z3 is an SMT solver (satisfiability modulo theories) developed at Microsoft Research. Unlike a SAT solver, which sees only boolean true and false, it handles conditions with types and arithmetic — `x < 255`, `a + b` and the like — directly, which is why it is widely used in program verification. Using it comes down to two steps: write the requirements as expressions, then ask whether those conditions can all hold at the same time. If they can, it returns a set of values that satisfies them; otherwise it returns `unsat` (unsatisfied).

The Python package for Z3 can be installed with this command:

```text
pip install z3-solver
```

Once installed, run the code below. It uses `inc`, the function from the contract example in the previous part: add one to an 8-bit unsigned integer, under the premise that the input is below 255. What we verify here is the postcondition `x + 1 > x`.

```python
from z3 import *

x = BitVec('x', 8)
s = Solver()
s.add(ULT(x, 255), ULE(x + 1, x))
print(s.check())
```

The output is:

```text
unsat
```

`unsat` means that no 8-bit integer satisfies both conditions at once — `x` below 255, and `x + 1` not greater than `x`. Phrased positively: under the premise `x < 255`, the statement `x + 1 > x` holds for every value that meets the premise. This is what a "proof" looks like inside this tool.

## 1. What Each Line of Code Does

`BitVec('x', 8)` is not an assignment. It declares a symbolic variable named `x` of type 8-bit bitvector. It carries no concrete value; it participates in the constraints under that name.

`Solver()` creates a list of constraints. `s.add(...)` puts conditions on the list, each one a statement about the symbolic variable. `s.check()` asks exactly one question: can the conditions on the list all hold at the same time.

`ULT` and `ULE` are unsigned less-than and less-or-equal. In z3py (the Python interface to Z3), a plain writing like `x < 255` defaults to signed comparison — a point we run straight into below.

Taken together: `x < 255` comes from the precondition (the input requirement that must hold before the call), and `x + 1 <= x` comes from negating the postcondition (the conclusion that must hold after the return). Add both conditions, the tool answers "no solution", and the function has passed verification.

## 2. It Never Tried a Single Value

This code contains no loop and no `for x in range(256)`; not one of the 256 values is enumerated. Everything it does is describe a set of constraints and then ask whether a solution exists.

Nothing in the code shows how the decision is carried out. `Solver()` only provides the interface; the real decision happens inside Z3, and the following parts will take that process apart step by step.

## 3. Remove the Premise and It Hands Back a Counterexample

Change the `s.add(...)` line in the first snippet and drop the precondition:

```python
s = Solver()
s.add(ULE(x + 1, x))
print(s.check(), s.model())
```

Running it again gives:

```text
sat [x = 255]
```

255 plus 1 wraps around to 0, and 0 is not greater than 255, so the negated statement holds. The tool does not merely answer sat — it prints the solution out. Among 8-bit unsigned integers only 255 wraps around, so this is the only counterexample, and it can be written straight into a test case.

The difference between the two kinds of output is now clear. sat carries back a set of concrete values; unsat carries nothing at all, because such values simply do not exist.

## 4. A Common Comparison Mistake

Replace `ULE` with the plain `<=`:

```python
s = Solver()
s.add(x + 1 <= x)
print(s.check(), s.model())
```

```text
sat [x = 127]
```

Why is 127 plus 1 not greater than 127? Because this `<=` is signed: among 8-bit signed integers, 127 plus 1 is -128, which is indeed less than 127.

The statement was meant to express a property of 8-bit unsigned integers (u8), but the program above actually executes with 8-bit signed integer (i8) semantics. This kind of mistake comes with no warning of any kind; it only returns a model (a model: a set of values the solver produces under which the constraints all hold) that contradicts what you expected.

![Figure 1. This query does three things: encode the variable, post the premise, and negate the postcondition. The three outcomes, in order, are: no solution at all; with the premise dropped, a single counterexample; and the comparison operator interpreted as signed.](/assets/img/verification-05-ten-lines-no-overflow/fig-05-three-steps-en.png)

## 5. Verifying Several Properties on the Same Premises

The same function usually needs several properties checked: whether the postcondition holds, whether an array index stays within bounds, whether some quantity always remains non-negative. These queries share one set of premises and each merely adds its own counterexample condition.

```python
s = Solver()
s.add(ULT(x, 255))
print(s.check())

s.push()
s.add(ULE(x + 1, x))
print(s.check())
s.pop()
```

The output is two lines:

```text
sat
unsat
```

The first query adds only the premise `x < 255`, and the answer is sat: the premises themselves are satisfiable, so the set of legal inputs is not empty. Were the premises unsatisfiable, every later query would pass vacuously because no legal input exists — the next part discusses that situation on its own.

`push` and `pop` mean exactly push and pop. The solver maintains a stack of constraint states: `push` freezes the current state onto the stack, and later `add` calls write in a new layer; `pop` discards that layer, restoring the list to the state it had when pushed, and every condition added above it is withdrawn along with it.

When verifying several properties, the shared premises are written once, each property adds its own counterexample condition, checked and withdrawn without interfering with the others, and the solver does not have to rebuild this state for every query. The price is a constraint stack to maintain — one extra layer of state in memory. The part on caching will return to this layer.

Up to this point, the constraints are written by hand. `inc` is a single line, so a person can write its `x + 1` directly. But switch to `page_count` from the first part (the function that rounds a total up into a page count), and a person has to keep two things in mind at once: which multiplication step overflows, and in which direction integer division rounds. Once the code grows branches and loops, the details that must be held simultaneously multiply, and writing constraints by hand stops being feasible.

Can code and contract be translated automatically into the statements to be proved? Yes — that work can be taken over by a verifier. The next few parts still write constraints by hand; `Solver()` is enough for this scale.

## 6. Where Z3 Came From

Z3 was started in 2006 as a collaboration between Nikolaj Bjørner and Leonardo de Moura at Microsoft Research. The prototype entered the 2007 SMT solver competition and took four first places and seven seconds; for the dozen years that followed it became close to the default option in program verification.

Bjørner is Danish. He earned his PhD at Stanford in 1998 under Zohar Manna, with a dissertation titled Integrating Decision Procedures for Temporal Verification, about integrating several decision procedures (dedicated algorithms that decide satisfiability for one class of constraints) for the verification of temporal properties. That integration is exactly Z3's core capability: arithmetic, bitvectors and arrays each carry their own decision procedure, and they are composed and used together. During his PhD he worked on the STeP project (Stanford Temporal Prover), studying the verification of reactive systems with his advisor.

After that he moved to industry. From 2000 to 2006 he worked in Microsoft's core file-system group on DFS-R, the distributed file-replication component for Windows, which shipped with Windows Server 2003 R2; the shared-folders feature of Windows Live Messenger was built on the same component. In 2006 he returned to logic and verification and developed Z3 together with de Moura.

de Moura received his PhD in computer science from the Catholic University of Rio de Janeiro (PUC-Rio) in 2000, then did automated-reasoning research at SRI International. He was also the principal designer of SAL (a symbolic analysis toolkit) and Yices 1.0 (an early SMT solver). That same year he joined Microsoft Research's RiSE group (Research in Software Engineering), the same group as Bjørner.

What drove Z3's development were two practical demands — program verification and dynamic symbolic execution — not academic interest. Dynamic symbolic execution replaces concrete inputs with symbols, so one run collects constraints along many paths at once. A batch of internal Microsoft tools all needed a solver that was fast enough and general enough, including Spec# (a C# dialect with contracts), Boogie (an intermediate verification language), Dafny (a programming language with specifications), and the Static Driver Verifier (which checks whether drivers obey kernel rules). Z3 was built precisely to meet that demand. Later, de Moura also worked on the interactive theorem prover Lean, extending his reach from automated solving to interactive proving.

## 7. Closing

Nothing in the code above reads like a step of a proof. It states the requirements as a set of constraints and asks whether a solution exists. The proof happens in the reasoning process that stays out of sight, and the human job is a single one: write the requirements in a form the tool can parse.

Of the solver's three possible answers, this part used two: unsat and sat. The third, unknown, will be handled on its own in the next part, and it is treated differently from both of the others.

## Further reading

- L. de Moura and N. Bjørner, [Z3: An Efficient SMT Solver](https://doi.org/10.1007/978-3-540-78800-3_24), TACAS 2008 — the tool's original paper.
- The official z3py guide, [z3guide](https://microsoft.github.io/z3guide/), where `BitVec`, `ULT`, `push` and `pop` all come with runnable examples, useful alongside the API documentation.
