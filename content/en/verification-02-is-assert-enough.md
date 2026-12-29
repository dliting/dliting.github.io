---
slug: verification-02-is-assert-enough
title: "Foundations of Program Verification (Part 2): From Assertions to Proofs"
date: 2026-12-28
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173204695
  date: 2026-12-28
translated: 2026-12-29
---
If the assertions from the tests are moved inside the function, checking the return value on every call, is that enough to make the function correct for every legal input?

A runtime check alone cannot manage it. It can catch that this call computed a wrong answer, but it cannot foresee what the next input will do. **Hand the same assertion to a static verification tool, and you can ask it to prove that the assertion holds every time the program reaches that point.**

This article first looks at what runtime assertions and compile-time assertions can each check, then uses three lines of code to show how a verification tool proves an assertion and reuses it in the reasoning that follows.

## 1. Putting the check inside the function

The paging function from the previous article has an error that is easy to miss. Computing `total + page_size - 1` in 32-bit unsigned arithmetic can wrap the intermediate result. Now write the condition that decides whether the page count is correct directly into the function.

```python
def page_count(total, page_size):
    if not (0 <= total <= 0xFFFFFFFF and 1 <= page_size <= 0xFFFFFFFF):
        raise ValueError("invalid total or page size")

    pages = ((total + page_size - 1) & 0xFFFFFFFF) // page_size
    assert (pages - 1) * page_size < total <= pages * page_size
    return pages
```

Both arguments are assumed to be integers here. The page count is computed with 32-bit wraparound simulated, while the assertion checks with Python integers that the pages suffice and that one page fewer would not.

`page_count(10, 0)` is rejected by the entry `if`. A page size of 0 is an input error the caller can foresee, and the function reports it by raising an exception.

`page_count(0xFFFFFFFF, 2)` has perfectly legal input, yet the computed page count is 0. With assertions enabled, the program raises `AssertionError` before returning. Here the implementation violates a condition it is supposed to meet itself.

Once these two kinds of check are mixed, the program's observable behavior can shift with build or startup options. Run under `python -O`, for instance, and the `if` still rejects illegal inputs while the `assert` never executes, so the wrong page count of 0 goes straight back to the caller.

## 2. Side effects of turning assertions off

With a runtime assertion enabled, every execution that reaches it evaluates the condition against the current values. Moving it into the function means every call that passes this point is checked, including inputs the tests never thought of. But until an input actually shows up, the program reports nothing early because of it.

Languages do not treat assertions the same way by default.

| Language | When runtime assertions take effect |
|---|---|
| C and C++ | With the assert header included, defining `NDEBUG` stops `assert` from evaluating |
| Java | Off by default; `-ea` at startup enables assertions in application code |
| Rust | `assert!` stays active in optimized builds; `debug_assert!` depends on the debug-assertions flag |

Turning assertions off can make the condition expression itself disappear. Suppose the C++ below reads one byte from an input stream, and everything looks fine during testing.

```cpp
int ch;
assert((ch = std::fgetc(stream)) != EOF);
```

With `NDEBUG` defined, the program reads not a single byte and `ch` is never assigned. If the function should return `false` at end of file or on a read failure, write it plainly instead.

```cpp
int ch = std::fgetc(stream);
if (ch == EOF) {
    return false;
}
```

Even when some errors are checked only in debug builds, operations like reading data or advancing a cursor should run on their own. Otherwise, while hunting a fault, enabling assertions can make the fault vanish.

## 3. What compile time can check

If some inputs are so hard to reach in tests, can the compiler catch problems earlier? C++'s `static_assert` really does deliver a verdict at compile time, provided the condition can be evaluated there.

Say a file format stores the page size in a 16-bit unsigned field. If the size is a configuration constant fixed at compile time, the code can check directly whether it fits the field.

```cpp
constexpr int page_size = 1000;
static_assert(page_size > 0 && page_size <= 65535,
              "page size out of range");
```

Change 1000 to 70000 and the build fails. Replace `page_size` with a runtime variable read from a request, and putting it in `static_assert` also fails the build. The two failures mean different things. The first says the condition is false; the second says the expression does not qualify as a constant expression at all.

That is the line between a **static assertion** and the static verification that comes next. The former evaluates a known constant; the latter must derive its conclusion from known conditions while the arguments' concrete values are still undetermined.

## 4. How an assertion becomes a proof step

Below is verification pseudocode. `x` and `y` are interpreted as mathematical integers, with machine-integer overflow set aside for now. `assume` marks a hypothesis accepted in the reasoning; `assert` marks a condition to be proved.

```text
assume x >= 0
y = x + 1
assert y > 0
```

Run it with `x = 2`, get `y = 3`, and the check ends there. A verification tool instead keeps `x` symbolic. It knows `x ≥ 0` and `y = x + 1`, so the goal `y > 0` reduces to a simple question.

> Whenever `x ≥ 0`, is `x + 1 > 0` certain?

The reasoning used the meaning of the assignment without ever picking a value for `x`. Change the last line to `assert y > 1` and the run with `x = 2` still passes, while `x = 0` makes the assertion fail.

![Figure 1. For the same increment code, the left runs input 2 while the right derives y positive from x nonnegative. With the assertion changed to y greater than 1, the left still passes and the right finds the counterexample x equals 0.](/assets/img/verification-02-is-assert-enough/fig-02-composability-en.png)

*Figure 1. What one and the same assertion means in a single run versus static verification; the last row contrasts the strengthened assertion.*

In 1969, C. A. R. Hoare gave a rule of inference for assignment while discussing program proofs. In the notation now called the **Hoare triple**, the reasoning above is written

```text
{ x >= 0 }  y := x + 1  { y > 0 }
```

The assignment sits in the middle, with the condition to hold beforehand on the left and the condition to guarantee after normal termination on the right. Reading with the code, `x ≥ 0` establishes `y > 0`. Reading backwards shows what the assignment rule is for. To make `y > 0` hold after the assignment, substitute the right-hand side of the assignment for `y`, and the obligation before the assignment is `x + 1 > 0`.

The same rule applies to the paging function. Only, substituting for `pages` must carry the low-32-bit masking along. Skip that step and the proof is about a different program.

## 5. Assertion versus assumption

Now suppose one more line follows the increment, computing `100 / y`. The tool must also rule out division by zero. The `y > 0` just proved comes in handy: as long as `y` has not changed, `y ≠ 0` follows from it.

That is one reason to place assertions in the middle of a function. When verifying a Java method with OpenJML, for example, a complex computation can be split into steps, each with an intermediate condition written down as a JML `assert`. The tool proves the assertion, then uses it to derive the next step.

What if an assertion is hard to prove — does swapping `assert` for `assume` work? Drop the opening bound on `x` and look at the case that keeps the assertion.

```text
y = x + 1
assert y != 0
z = 100 / y
```

With `x = -1`, `y` is exactly 0, and the tool cannot prove the assertion. Change it to `assume y != 0`, and the tool only keeps considering the cases where `y` is nonzero. The division check passes, but the input `x = -1` has quietly left the reasoning.

The difference: **an assertion demands a reason; an assumption uses the condition as the reason directly.** The `assume` here is the logical hypothesis of verification languages. C++23 has a same-named [optimization hint](https://eel.is/c++draft/dcl.attr.assume); the two serve different purposes, and neither is a runtime input check.

## 6. From internal assertions to interface contracts

Split the opening paging function into two layers. The outer layer keeps the `if` and checks both argument ranges; the inner layer only computes the page count. Take one requirement alone: the caller must guarantee `page_size > 0`. When verifying the inner function, should that condition be written as `assert` or as `assume`?

As an internal assertion, the tool must prove it at the entry, and an integer type alone cannot rule out 0. As an assumption, the tool never checks whether any caller passed 0.

Written as the interface precondition `requires page_size > 0`, the two duties connect. The function body may use it when being verified, and every call site must prove it. The `if` in the outer function supplies exactly the evidence. The next article turns to the other direction, how a caller uses what a function promises about its return value.

## Further reading

- Hoare, [An Axiomatic Basis for Computer Programming](https://sites.cs.ucsb.edu/~kemm/courses/cs266/acmhoare69.pdf), 1969.
- OpenJML, [assertions](https://www.openjml.org/tutorial/AssertStatement) and [assumptions](https://www.openjml.org/tutorial/AssumeStatement).
- Python documentation, [the assert statement](https://docs.python.org/3/reference/simple_stmts.html#the-assert-statement).
