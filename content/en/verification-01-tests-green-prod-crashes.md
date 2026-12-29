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
A paging function of a single line of code passed a million random runs without a hitch. Given a different set of inputs, it computed forty-something billion records into zero pages. What kind of test case finds that?

For tests to catch an error, two problems have to be solved at once. **Which inputs trigger the error, and once the result is in hand, what do you rely on to call it wrong?** This article uses the paging computation to show how to distill, from the business requirement, a correctness condition that serves both testing and proving.

## 1. One more record, two billion fewer pages

Let `total` be the number of records and `page_size` the maximum records per page. A final partially filled page still counts as one page, and an empty result returns 0. The common formulation adds `page_size - 1` to the total and then does integer division.

Assume both arguments are 32-bit unsigned integers, with page size at least 1. Python's own integers do not overflow at 32 bits, so the code below keeps only the low 32 bits with `& MASK`, simulating unsigned wraparound.

```python
MASK = (1 << 32) - 1

def page_count(total, page_size):
    return ((total + page_size - 1) & MASK) // page_size
```

The interface accepts any total in the whole 32-bit unsigned range. When writing the test, we narrowed the total to ten thousand and the page size to at most one thousand, matching everyday business scale, and generated one million random input pairs inside that box. To compute the expected value independently, the test uses `divmod` to find how many full pages fit and whether a remainder is left over.

```python
from random import Random

rng = Random(42)
for _ in range(1_000_000):
    total = rng.randint(0, 10_000)
    page_size = rng.randint(1, 1_000)
    full, rest = divmod(total, page_size)
    assert page_count(total, page_size) == full + (rest != 0)
```

All one million checks passed. Now fix the page size at 2 and compare two calls whose totals differ by one.

| Total records | Correct pages | Actual return |
|---:|---:|---:|
| 4,294,967,294 | 2,147,483,647 | 2,147,483,647 |
| 4,294,967,295 | 2,147,483,648 | 0 |

On the second call the numerator before the division is exactly 2³², and its low 32 bits are all zero. The correct page count fits comfortably in a 32-bit unsigned integer; it is the intermediate result that fails.

## 2. Which inputs the random test missed

Write `M = 2³² - 1` for the largest 32-bit unsigned integer. The largest numerator the test ever produces is `10,000 + 1,000 - 1 = 10,999`. As long as the generator's range stays the same, another hundred million runs will never touch the wraparound.

Is it then enough to test 0, 1, and the maximum value? Write down the condition under which the numerator leaves the representable range, and the boundary becomes plain.

```text
total + page_size - 1 > M
```

The comparison here is over mathematical integers. Equivalently, once the page size is fixed, the last total that still computes correctly is `M - (page_size - 1)`. Change the page size from 2 to 100 and the first wrong input moves from `M` earlier to `M - 98`.

![Figure 1. A diagonal in the input plane splits the correct region from the wraparound region. Fixing the page size, take adjacent totals on either side of the line to build a test pair.](/assets/img/verification-01-tests-green-prod-crashes/fig-01-two-questions-en.png)

*Figure 1. The wraparound boundary of the paging formula depends on both parameters; the right side zooms in on the two adjacent inputs at a page size of 100.*

If each argument is sampled independently and uniformly over its full legal range, the probability of landing in the wraparound region approaches one half, and this error is easy for such a random test to find. The earlier million runs all passed only because the generator covered a tiny patch in the bottom-left corner.

In practice the relation itself suggests the inputs. With page size 1 the numerator is just the record total and cannot wrap. With page size above 1, compute the boundary first, then test the boundary value and the next legal value after it. At 100 records per page, that means testing `M - 99` and `M - 98`. In boundary value analysis, besides the upper and lower limits of a single parameter, **relations between parameters also form boundaries.**

## 3. How to tell a correct page count from a wrong one

The error-triggering input is now at hand. What happens if a test checks the result with the assertion below?

```python
total, page_size = MASK, 2
pages = page_count(total, page_size)
assert pages == ((total + page_size - 1) & MASK) // page_size
```

The assertion passes. Both sides of the equals sign truncated the numerator to 0. Testing calls the basis for judging a result right or wrong the **test oracle**. The `divmod` from the opening test recognizes this error precisely because it does not repeat the possibly wrapping addition that lives in the code under test.

What if you would rather not rewrite the paging algorithm to check it? Go straight from the requirement.

Take 10 records with 3 per page. Require only that "all pages hold all the records," and 4, 5, even 100 pages all pass. One condition is missing, that one page fewer would not hold them. The two conditions together pin down the correct page count uniquely.

```python
def valid_count(total, page_size, pages):
    return (pages - 1) * page_size < total <= pages * page_size
```

The right-hand side guarantees the records fit; the left guarantees the page count is minimal. When the total is 0, plugging in `pages = 0` gives `-page_size < 0 <= 0`, which holds as well.

Python's full integer precision is kept here on purpose. If the check also used 32-bit unsigned arithmetic, zero minus one would wrap, and pages multiplied by page size could overflow too.

## 4. From test cases to a universal statement

With `valid_count` in hand, drop it into the earlier random loop and check each return value. Now the test only states what property a correct result must satisfy, instead of precomputing an answer for every input.

In 2000, Koen Claessen and John Hughes showed, in the paper introducing the Haskell testing tool QuickCheck, how to write properties as programs and let the tool generate inputs and check them. The approach is now known as **property-based testing**. The input generator and the property improve independently. Keep the same `valid_count` and you can alternate between everyday inputs and inputs near the boundary.

The same property can also be the target of a program proof. You only have to state its range explicitly.

> For every integer with `0 ≤ total ≤ M` and `1 ≤ page_size ≤ M`, let `pages = page_count(total, page_size)`; then `valid_count(total, page_size, pages)` holds.

A statement that asserts something of every value in a range is a **universal statement**. To refute it, the first input from the opening table, the one returning 0, is enough. To prove it, however many spot checks pass, as long as unchecked inputs remain you need a reason they satisfy the requirement too.

## 5. A different algorithm, and how to be sure it is right

Since the addition is where things break, divide first.

```python
def page_count_fixed(total, page_size):
    full, rest = divmod(total, page_size)
    return full + (rest != 0)
```

This is exactly the algorithm the opening test used as its oracle. To decide whether it works for all legal inputs, start from the definition of integer division. Write `q` for the quotient, `r` for the remainder, and `s` for the page size; then `total = q × s + r` with `0 ≤ r < s`.

- If `r = 0`, the returned `q` pages fill exactly, and one page less holds less than the total.
- If `r > 0`, `q` pages cannot hold the remaining `r` records, and since `r < s`, one more page suffices.

Could that plus one wrap around again? The one is added only when a remainder exists. In that case `q + 1 ≤ q × s + r = total ≤ M`, so even storing the page count in a 32-bit unsigned integer cannot overflow.

In his 1972 Turing Award lecture, *The Humble Programmer*, Dijkstra observed that testing is good at revealing bugs but cannot confirm their absence by sampling. The paging function's inputs are finite, and brute force could in principle check every combination, but there are close to 2⁶⁴ of them. Splitting on whether the remainder is zero explains why the new algorithm works for every single one.

In Python, `assert valid_count(total, page_size, pages)` can check the return value directly. But if that assertion were written into the function itself, would it deliver the same guarantee? The next article starts there.

## Further reading

- Dijkstra, [The Humble Programmer](https://www.cs.utexas.edu/~EWD/ewd03xx/EWD340.PDF), 1972 Turing Award lecture.
- Claessen and Hughes, [QuickCheck: A Lightweight Tool for Random Testing of Haskell Programs](https://doi.org/10.1145/357766.351266), 2000.
