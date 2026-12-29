---
slug: verification-03-where-preconditions-go
title: "Foundations of Program Verification (Part 3): Preconditions and Postconditions"
date: 2026-12-29
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173228014
  date: 2026-12-29
translated: 2026-12-29
---
The arguments and the return value are both checked at runtime — what more can program proof tell us?

A runtime check says whether this call conforms to the contract. Program proof goes further and confirms that the function keeps its contract for every legal input. With function contracts, a verification tool checks caller and callee separately, without re-analyzing the function body at every call site. The method is **modular verification**.

This article works through a function that calls an increment function twice in a row, where the first call's result feeds the second. If the tool cannot prove that middle argument legal, how do you tell a boundary bug in the code from a condition missing in the contract?

## 1. The function contract

The function `inc` below adds one to its input. In the pseudocode, `u8` is an 8-bit unsigned integer with values from 0 to 255.

```text
fn inc(x: u8) -> u8
  requires x < 255
  ensures  result > x
{
  return x + 1
}
```

The two lines under the signature form this **function contract**, assigning each side of the call its responsibility.

- `requires` states the **precondition**: the caller must guarantee the `x` it passes is below 255.
- `ensures` states the **postcondition**: whenever the precondition holds, `inc` must guarantee that on normal return the value `result` exceeds the input `x`.

Why exclude 255? In 1969, C. A. R. Hoare, in the paper [that introduced Hoare logic](https://sites.cs.ucsb.edu/~kemm/courses/cs266/acmhoare69.pdf), already discussed what happens when one is added to the largest integer. For this example's `255 + 1`, under the three rules he listed the operation may yield no result, saturate at 255, or wrap to 0.

Here `u8` addition uses the wraparound rule, while arithmetic inside contracts is evaluated over mathematical integers. The precondition rules out the single input that wraps, so `inc` guarantees `result > x` for every legal input.

## 2. How the two sides use the contract

As early as 1967 Robert Floyd proposed [a way to verify programs](https://userweb.cs.txstate.edu/~rp31/papers/Floyd.pdf): annotate the edges of a flowchart with assertions stating which conditions should hold when execution reaches them, then reason edge by edge about whether each step carries the entry assertion through to the exit assertion.

At a function call, **the condition one side must prove is exactly the hypothesis the other side may use.**

| Contract clause | Proving `inc`'s implementation | Proving a caller |
|---|---|---|
| Precondition | may be assumed at function entry | must be proved before the call |
| Postcondition | must be proved at normal return | may be used as known after normal return |

Verifying `inc`, then, may assume `x < 255`, because every caller proves its argument meets the condition. Delete the precondition and write `assert x < 255` at the top of the body instead, and the tool must prove that assertion there — the `u8` type alone cannot rule out 255.

Now see how a caller uses the postcondition. The `twice` below calls `inc` twice in a row.

```text
fn twice(x: u8) -> u8
  requires x < 254
  ensures  result > x
{
  let y = inc(x)
  let z = inc(y)
  return z
}
```

Running `twice(100)`, the first call actually returns 101. But from `inc`'s contract the tool can only derive `y > 100`, and within `u8` that admits everything from 101 to 255 — and 255 exactly violates the second call's precondition.

Rewrite `inc`'s body as `return 255` and, for every input below 255, it still satisfies `result > x`, yet the second call is guaranteed to breach its precondition. On this contract alone the tool cannot tell the two implementations apart.

If `inc` really promises "plus one", strengthen the postcondition to `ensures result == x + 1`. The addition satisfies it; the always-255 implementation no longer does.

With the equation, the tool can connect the two calls. The figure marks the three propositions that must be proved to verify `twice`, its **proof obligations**.

![Figure 1. Verifying twice: first prove x below 255, then y below 255 from y equals x plus one, then z above x from z equals x plus two. The right column works the largest legal input 253.](/assets/img/verification-03-where-preconditions-go/fig-03-contract-en.png)

*Figure 1. The proof for the two calls; the right column works through the largest legal input, 253.*

From `x < 254`, `x` is at most 253, so the first call's precondition holds. The first result `y = x + 1` is at most 254, still under the second call's precondition. The second result `z = y + 1` is at most 255. **255 may be the final result, but it can never again be an input to `inc`.**

Combine the two equations into `z = x + 2`; hence `z > x`, and `twice`'s postcondition is proved.

## 3. How strong should the contract be?

`twice` was just proved to return `x + 2` — why may its postcondition still state only `result > x`?

It depends on what the caller needs. If the caller only cares that the result grew, the weaker guarantee suffices. If it wants to call `inc` on the result, it needs to know the result stays under 255. Stating `result == x + 2` lets a caller work out that one more `inc` is safe only when `x < 253`. The price is that any future replacement of `twice`'s implementation must also increase the result by exactly 2.

The precondition's strength decides directly which inputs may come in. Loosen `twice`'s precondition from `x < 254` to `x < 255`: which inputs pass the first call's check but fail the second? Enumerate all 256 inputs in Python 3.13, using `% 256` to simulate 8-bit wraparound.

```python
def inc(x):
    return (x + 1) % 256

print([x for x in range(256) if x < 255 and inc(x) >= 255])
```

```text
[254]
```

With `x = 254` the first call does return 255. Even a full analysis of `inc`'s implementation cannot prove the second call legal there.

Tighten the other way, to `x < 10`: the proof still goes through, but inputs 10 through 253, perfectly handleable, are shut out. Push it to `x < 0` and no legal `u8` input remains. Then "for every legal input the result exceeds the input" holds no matter what the function returns — logically, a case of **vacuous truth**.

## 4. Object state and side effects

What can a postcondition describe when the function mutates an object and returns nothing?

In 1992, Bertrand Meyer's article [introducing Design by Contract](https://www.kth.se/social/files/59526bfb56be5b4f17000807/meyer-92-contracts.pdf) gave, in Eiffel, a routine `put_child` that adds a child node to a tree node. Its `require` clause demands a non-null node reference; its `ensure` clause lists two postconditions.

```eiffel
ensure
    new.parent = Current;
    child_count = old child_count + 1
```

`new` is the incoming node and `Current` the node being modified. The first line requires `new`'s parent to point at `Current`. The second compares the child count at two moments: `old child_count` is the value before the call, the plain `child_count` the value at normal return.

Check the count alone and attaching the wrong node still passes. Conversely, if the implementation keeps its own counter, forgetting to bump it still passes the parent check.

Suppose every node also has a name. Even with both postconditions true, the caller cannot conclude the node was not renamed. A contract can add a **frame condition**, listing the storage locations the function may modify. If the name field is not among them, the caller may conclude it stayed unchanged.

## 5. From checking contracts to proving programs

Design by Contract prescribes each side's duties. The same contract can be checked at runtime or used for static verification.

Eiffel built `require` and `ensure` into the language, and developers [choose which runtime checks to enable](https://www.eiffel.org/doc/eiffelstudio/Setting_the_assertion_level).

[.NET Framework's Code Contracts](https://learn.microsoft.com/en-us/dotnet/framework/debug-trace-profile/code-contracts) express contracts as method calls, with tooling that includes both a runtime checker and a static analyzer.

Java programmers can write contracts in source comments with the Java Modeling Language (JML); OpenJML either generates runtime checking code or statically verifies method implementations and call sites.

Back to the opening example. `inc` adds one; the contract guarantees only `result > x`. What do the two kinds of check conclude about the second call?

| Check | Can it confirm `y < 255`? |
|---|---|
| Runtime check of `twice(100)` | Yes. This run's actual `y` is 101 |
| Static verification of `twice` from the contract | No proof. Even with input 100, the contract admits `y` = 255 |

Telling a contract gap from a code error hinges on whether the first call can really return 255. For input 100 the contract allows that result while the code only ever returns 101. Put the plus-one guarantee into the contract and the original `twice` is proved correct for every legal input. Widen the input range to include 254 and the code does produce 255 — then the range or the implementation must change.

The next article covers how verification tools turn these proof obligations into a search for counterexamples.

## Further reading

- [OpenJML: method calls and modular verification](https://www.openjml.org/tutorial/MethodCalls)
- [OpenJML: runtime assertion checking](https://www.openjml.org/tutorial/RACCompilation)
- [OpenJML: frame conditions](https://www.openjml.org/tutorial/FrameConditions)
