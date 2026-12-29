---
slug: verification-01-tests-green-prod-crashes
title: "Foundations of Program Verification (Part 1): Test Boundaries and the Universal Claim"
date: 2026-12-28
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173204630
  date: 2026-12-28
translated: 2026-12-29
---
All unit tests pass, and the program still misbehaves after release; this is a recurring pattern in engineering. This article uses one concrete function to show where that gap comes from, why adding more test samples cannot close it, and why the question becomes answerable once "holds for all inputs" is posed as a proposition and handed to a solver to decide.

Start with an error pattern that really happened. A function computing a page count had hundreds of unit test cases, a million random runs, all passing. After release it returned a negative page count on some customer's data.

The function that broke is a single line, the common way to round a total up into a page count.

```c
int page_count(int total, int page_size) {
    return (total + page_size - 1) / page_size;
}
```

Some variant of it sits in almost every backend project. The addition is where it breaks: `total + page_size - 1` overflows when the arguments approach the limit. Take 32-bit signed integers: with `total` at 2147483647 and `page_size` at 2, the intermediate result 2147483648 is out of range, and common implementations wrap it in two's complement to -2147483648; dividing by 2 then yields a negative number. The standard calls this overflow undefined behavior — the compiler is free to produce something else, and what happens depends on the implementation.

Errors like this share one trait. They sit outside the "reasonable range" the tests covered. The overflow is only the symptom; the harder part is that the failure cannot be reached at all inside the range those tests sampled. Below: first where a test's input range comes from, then why the checking condition goes wrong together with the implementation, and finally how another family of methods sidesteps "picking samples" altogether.

## 1. People choose the input range

In the test code below, `page_count` is an equivalent Python version of the C function above, and the input bounds are the two upper limits estimated from the business scale.

```python
import random

for _ in range(1_000_000):
    total = random.randint(0, 10000)
    page_size = random.randint(1, 1000)
    assert page_count(total, page_size) == (total + page_size - 1) // page_size
```

A million cases, all passing. But what they checked was `total` at most ten thousand and `page_size` at most one thousand. Those two bounds were not read off the function; the test author estimated them from the business — a thousand rows per page, fewer than ten thousand rows in total, comfortably inside range.

The function's real domain is the pair of 32-bit integers, about 1.8×10¹⁹ combinations. Every input that test could possibly draw falls inside ten million of them, less than one part in a trillion. The error lives on the uncovered side.

Widen the bounds to `INT_MAX` and the odds rise sharply: sampling both arguments independently and uniformly over `[1, INT_MAX)`, the probability that their sum exceeds the limit approaches one half. But even a hit leaves a second problem to solve.

## 2. A hit is useless without an independent check

Random testing needs a checking condition, an assertion that decides whether the result is right. The condition the test above uses is:

```python
page_count(total, page_size) == (total + page_size - 1) // page_size
```

Left and right are the same formula. The implementation and the checking condition use the same arithmetic; when the implementation is wrong, the condition is wrong with it, and the two mistakes corroborate each other while the test still passes.

Testing has a name for this, the test oracle problem, meaning the ground for deciding "is this result right" may itself be unreliable. It is not limited to random testing. Any scheme that uses the same formula as both implementation and baseline is exposed, such as checking code against data the code itself processed.

To actually catch this error, the checking condition has to come from outside the function: "the page count cannot be negative," or "pages times page size is at least the total." Such statements are independent of the implementation, which is what lets them detect an implementation error at all.

So testing has to get two things right at once, first picking inputs that fail, then writing a condition that recognizes the failure. Both depend on human judgment, and human judgment misses exactly the same spot.

## 3. Once parameters multiply, combinations stop working

With one or two parameters, enumerating boundary values is still feasible. The technique of taking boundary values and combining them is called **boundary value analysis**, and it works only when there are few parameters and each has clear boundaries. Every added parameter multiplies the cost exponentially, a phenomenon called **combinatorial explosion**. Suppose each parameter takes just five representative values, namely zero, one, the maximum, the maximum minus one, and a typical business value. Then:

| Parameters | Combinations | Feasibility |
|---:|---:|---|
| 2 | 25 | by hand |
| 5 | 3125 | needs a script |
| 10 | 9765625 | runs, but no one can read the results |
| 20 | 9.5×10¹³ | not feasible |

The numbers are illustrative; different parameters have different numbers of boundary values.

And that only covers "each parameter at its own boundary." Real errors often live in combinations. The overflow fires when the two arguments' sum crosses the limit, so with `total` at the ceiling even `page_size` = 2 triggers it, while inside the estimated business range no pairing comes close. What triggers the error is not any single parameter's boundary but the line two parameters draw together. Covering such combinations means taking the actual Cartesian product — every value of every parameter paired with every value of the others — so the table above is already optimistic.

"Widening the range a bit" therefore eases the symptom without changing the nature of the problem. Testing always judges on a finite sample, and how the sample was picked decides what the test can see.

![Figure 1. Two ways of asking: run finitely many inputs one at a time, or ask once whether a counterexample exists](/assets/img/verification-01-tests-green-prod-crashes/fig-01-two-questions-en.png)

*Figure 1. Two ways of asking. The left runs a finite set of inputs one by one; the right asks in one shot whether a counterexample exists. The red region is where the overflow actually happens, and sampling usually never reaches it.*

## 4. Change the question

Testing asks: **is the result right for this input?** Each question eliminates one input. Covering the whole input space means asking about every input.

Dijkstra's 1972 Turing Award lecture, *The Humble Programmer*, contains a line that has been quoted for fifty years: program testing can be a very effective way to show the presence of bugs, but is hopelessly inadequate for showing their absence. His remedy was proofs written by people. Between 1972 and the writing of this article (2026) more than half a century has passed, and the sentence still holds; only now the second half has tools that can take over.

The other question is: **does there exist an input for which the result is wrong?** This is a question about the whole, and it has only three answers, namely find such an input, prove none exists, or fail to answer at all (the tool neither finds a counterexample nor proves absence). This way of asking is not new; critical modules in compilers, cloud infrastructure, and chip design have relied on it for years.

The first two answers are both stronger than any conclusion testing can produce:

- finding such an input yields a reproducible counterexample, far more precise than "some case failed";
- proving none exists means the function holds on all legal inputs, with respect to the properties the checking condition states. That is a conclusion testing cannot reach.

Proving absence sounds unrealistic, and it does have a precondition. What the function should do must first be written as a precise, machine-readable statement. Only then does "wrong result" have a definition, and "does such an input exist" become a question that can be answered.

This path has costs:

- you must write a specification, one precise statement of what the function should do. For boundary-sensitive code this usually costs less than investigating one production incident; for a throwaway script it obviously does not pay;
- it covers only properties expressible as logic formulas. Numeric ranges, structural constraints, state invariants (properties that must hold in every legal state) are in scope; performance, availability, and user experience are not;
- the tool can fail to answer. It may time out, or declare the formulation unsupported, and then a person decomposes the problem or supplies an intermediate fact.

So it complements testing rather than replacing it. Tests confirm the common paths actually run, and specifications cover the parts that "cannot be reached by running but must still be right."

## 5. Which code is worth the investment

Not every function deserves a specification. A rough rule, consider it when at least two of these hold:

- **you can state a checking condition independent of the implementation, and the interaction between parameters is too rich to enumerate in cases**. With only the first half, more cases will do; with only the second, there is no specification to write anyway;
- **the cost of being wrong is high**. Money arithmetic, permission checks, index computation, protocol parsing — one mistake is an incident;
- **it is called in many places, or reused by others**. A specification written once pays off in proportion to the number of callers.

Conversely, one-off data scripts and pure forwarding glue fail the first test outright.

## 6. What comes next

This article argued only why sampling is not enough; it did not yet say how to stop sampling. The next few articles follow one thread: write "what the function should do" in machine-readable form, see how questions like "is there a counterexample" get answered, and then run a first example through an off-the-shelf tool. By then `page_count` will have become a question you can hand to a tool directly.

One exercise to leave open: complete one sentence about what `page_count` should do, starting from "the returned page count must satisfy ____." Most people's first instinct is "pages times page size is at least the total." That is not wrong, but it is too weak: with total 10 and page size 3, returning 4 pages is right, and returning 5 or 100 satisfies the sentence just as well; illegal inputs like `page_size` = 0 slip through too. A first specification almost always fails right here, not because it is wrong but because it is not tight enough. How to tighten that sentence is what the contract articles develop, step by step.

## Further reading

- Dijkstra, [*The Humble Programmer*](https://doi.org/10.1145/355604.361591) (1972 Turing Award lecture) — the origin of "testing cannot show the absence of bugs," and why he thought programmers should reach for proofs.
- Myers, [*The Art of Software Testing*](https://doi.org/10.1002/9781119202486) (first edition 1979, 3rd edition 2012) — the classic text on test design; reading it makes the boundary of the sampling idea visible.
