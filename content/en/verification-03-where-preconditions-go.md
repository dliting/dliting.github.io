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
Within the framework of Hoare logic, a function contract usually consists of two specification statements. One states an input property the caller must guarantee before the call — the precondition; the other states a result property the implementation must guarantee when it returns — the postcondition. Both statements are written on the function signature.

A complete contract may carry further clauses, such as a frame condition (saying which state the function is allowed to modify), invariants, and termination requirements. The precondition and the postcondition are singled out here because they draw the most basic boundary of obligation between caller and implementation.

The previous article showed that the same condition written inside a function body is only a debug-time runtime assertion, while the same condition on the signature becomes an interface clause that callers can read and tools can check. Not one word differs; the force of the two is completely different. This article goes on to show how the two statements divide the work, which names each may mention, what goes wrong when either is written too strong or too weak, and why their strengths must be considered together.

## 1. Two positions, two duties

Looking only at input and output properties, a signature carries two statements: the one that must hold before the call is the precondition; the one that must hold when the function returns is the postcondition.

The snippet below is illustrative, borrowing Rattle's `requires` and `ensures` written on the signature. It does not compile; it exists only to line the positions up. `u8` means the fixed-width integers 0 to 255; adding one to 255 wraps back to 0.

```
fn inc(x: u8) -> u8
  requires x < 255
  ensures  result == x + 1
{
  x + 1
}
```

The `requires` clause constrains the caller: to use this function, you must first keep `x` below 255. The `ensures` clause constrains the implementation: no matter how the body is written, the return value must be the argument plus one. `result` is the name of the return value inside a postcondition.

## 2. A precondition moves the obligation, it never cancels it

`requires x < 255` invites a misunderstanding: that the hard part has been pushed onto the caller and the implementation no longer has to care.

What actually happens is a transfer of obligation. The obligation does not disappear; it changes hands. Inside the function, only the legal inputs are the implementation's responsibility — that is the part that is saved. In exchange, every call site gains one obligation: to prove that the `x` it passes really is below 255. One large proposition that had to hold for all inputs becomes a proposition that holds for all legal inputs, plus one small proposition at each call site.

How the obligation reaches the callers shows in a function that calls `inc` twice.

```
fn twice(x: u8) -> u8
  requires x < 254
  ensures  result > x
{
  inc(inc(x))
}
```

For `twice` to pass, two proofs must be handed over at the points of call. The inner call demands `x < 255`, which `twice`'s own precondition `x < 254` implies. The outer call demands `inc(x) < 255`, and that one does not follow from "the return value is greater than the argument", because being greater than `x` sets no ceiling on the value. Write `inc`'s postcondition fully, as `ensures result == x + 1`, and the outer proof becomes `x + 1 < 255`, again implied by `x < 254`. Only when both proofs hold does `twice` pass. Whichever proof fails, the error lands on that line of call, never inside `inc`.

So a precondition is not a comment. It is an obligation that every call site must discharge.

Whether the transfer pays off depends on the number of call sites. A function called from two places, where both already check the boundary, is a good trade. A function called from a hundred places, where no caller may know the numeric range, gains a new burden.

A precondition can be wrong in two directions.

- **Too strong.** Write `requires x < 10`: the implementation verifies trivially, but most call sites cannot prove their own precondition, and the function is effectively unusable. In the extreme the set of legal inputs is empty, and then "every legal input satisfies the postcondition" holds automatically — the proof passes and the function means nothing. Such a pass is fake, and is called a vacuous pass; a later article returns to it.
- **Too weak.** Write nothing at all, and the implementation must handle 255 itself, which is the wraparound case described above.

## 3. A precondition may only name what callers can see

A precondition sits on the signature, so it can mention only names the caller can see: the formal parameters, the types, global constants, and pure functions the caller can read just as well. Local variables inside the body and intermediate values the computation produces halfway cannot be written into it.

The restriction is not a matter of style. A precondition is a proposition the caller must prove in its own code, and any name the caller cannot see has nothing to substitute for it — so it cannot appear in the proposition.

The converse also holds, and it is the more common use. If a requirement cannot be written into the precondition and can only live in the function body, then it is not a demand on the caller at all; it is an internal assertion about intermediate state. The two belong to different sides, and the obligations fall on different parties: one on the caller, one on the implementation.

## 4. A postcondition must characterize exactly

`ensures result >= 0` is always true for an unsigned return value and expresses no property at all. That postcondition is one kind of too weak: the proof passes, yet it establishes nothing about what the implementation does.

There is an operational way to judge strength. Replace the implementation with an obviously wrong version and see whether the postcondition notices. Change `x + 1` to `x`, and `result == x + 1` fails at once — the error is caught. Had the postcondition been the weaker `result >= x`, the same error would slip through.

The practice of deliberately breaking an implementation to see whether the contract notices is called mutation testing; a later article covers it.

## 5. Three names

A postcondition may use only three kinds of names: the formal parameters, `result`, and `old(expression)`. `old` takes the value from before entry and is needed only when the function changes state; that story waits for the article on objects and aliasing. Here only `result` is used.

With that, the three most basic parts of a contract are in place: formal parameters, precondition, postcondition. The body needs no extra line written for the contract; passing the check is enough.

![Figure 1. A contract splits the duty in two: the caller guarantees the precondition, the callee guarantees the postcondition. The three names a postcondition may use correspond to the entry value, the exit value, and the value at the moment of entry](/assets/img/verification-03-where-preconditions-go/fig-03-contract-en.png)

*Figure 1. The caller proves the precondition and receives the postcondition as a fact; the body assumes the precondition and proves the postcondition. The three names allowed in a postcondition are the entry value, the exit value, and the value at the moment of entry.*

## 6. Summary and origins

| Question | Precondition | Postcondition |
|---|---|---|
| What it answers | what the caller must guarantee | what the function guarantees |
| Where it is written | on the signature, before the call | on the signature, after the return |
| Whose obligation | the caller | the called function |
| Ways to get it wrong | too strong, callers cannot discharge it; too weak, the implementation carries it | too weak, the proof proves nothing; too strong, the implementation cannot prove it |

The point of a precondition is not to lighten the implementation's burden but to hand the obligation explicitly to the caller. Every call site carries its own share, and none can be skipped.

This notation comes from mathematics, not from engineering practice. In 1967 Floyd proposed using assertions to give meaning to flowcharts; in 1969 Hoare organized it into a set of rules that can be derived mechanically, later called Hoare logic (also Floyd-Hoare logic). The pair of positions, before the call and after the return, has been fixed since those two papers. Hoare's rules number only a handful, and the one for loops asks the author to supply an invariant: a property that holds at the start of every iteration. That gap — a human must provide the invariant — existed in 1969, and more than fifty years later, as of this writing in 2026, it is still open.

Current practice splits into two routes. One hands invariant inference to tools, starting from Cousot's abstract interpretation of 1977: analyzers derive a batch of invariants from the code themselves, limited to intervals, linear relations, and convex polyhedra, and whatever is inferred need not be written by hand; this route is mature inside embedded static analysis. The other writes invariants into the language and requires the author to state them: Dafny, Why3, and SPARK still ask authors for loop invariants today, while the tools check whether the given invariant is strong enough. Both routes are in use, and a method that needs no human-provided invariant yet covers arbitrary loops does not exist yet. The article on loops will unfold both.

In the late 1980s, Bertrand Meyer, designing Eiffel, named this style Design by Contract, and the word *contract* entered the engineering vocabulary from there.

## 7. What Design by Contract Became in Engineering

Readers who know Design by Contract will naturally wonder: these two statements have been written in engineering for decades — what is this series adding?

Eiffel turned the two positions into language keywords. `require` and `ensure` sit directly on routine signatures; checking levels are set at compile time, and by default each check runs at runtime, with a violation raising an exception on the spot. The very same contract text is harvested by documentation tools into the interface description. Humans and tools read one and the same text — that is the precondition for Design by Contract to work in Eiffel. Contracts are also inherited: when a subclass redefines a routine, it may only weaken the precondition and strengthen the postcondition.

Other mainstream languages never made these clauses syntax. Their landing points differ, but every one of them stops at checking and never reaches deciding.

.NET shipped code contracts in Framework 4.0 (2010): `Contract.Requires` and `Contract.Ensures` written at the top of a method, paired with a static checker, cccheck, that turns part of the contracts into compile-time warnings; contract code is excluded from the build by default and must be switched on in project settings. The facility did not survive: official documentation states it is unsupported from .NET 5 on, with nullable reference types as the replacement.

Java says the most about the situation. The language still has no contract keyword, and engineering practice splits across three paths.

The first is library calls: `Objects.requireNonNull`, Guava's `Preconditions`, Spring's `Assert` — all argument checks at the top of the function, throwing on violation. The second is annotations plus static analysis: JSR-305's `@Nonnull` and the newer JSpecify describe nullability conventions, and analyzers such as Checker Framework and NullAway report violations at compile time. The third is the `assert` statement, off by default — the article on assertions already described its standing in release builds.

All three paths land only at function entry, governing arguments that must be non-null, indices that must be in range, enum values that must be legal — in other words, what this article calls the precondition. For what a return value should satisfy, Java has neither a place to write it nor a tool to read it; a property like `result == x + 1` can only live as an assertion inside a unit test. Contracts for Java, open-sourced by Google in 2011, tried to fill the gap: `@Requires` and `@Ensures` annotations state contracts, bytecode rewriting enforces them at runtime — the style already close to Eiffel's — and it never caught on.

The line that actually moved toward proof is JML. From 1999 it gave Java an annotation-style specification language whose `requires`, `ensures`, and `invariant` read almost exactly like this article's; OpenJML turns the specifications into proof obligations handed to an SMT solver, KeY does semi-automated proof over a similar specification language, and the earlier ESC/Java followed the same idea. This line never became mainstream engineering, and the main reason lies not in tool capability but in the burden of the language itself: Java's aliasing, exceptions, and inheritance make a specification that passes checking often longer than the implementation, and the maintenance cost then outweighs the gain.

| Practice | Where the contract is written | Who checks it | Conclusion available |
|---|---|---|---|
| Eiffel | language keywords | checked at each call at runtime | this call did not violate the contract |
| .NET code contracts | method calls at the top of methods | runtime checks plus a static checker | the static checker reports the violations its coverage catches |
| Java library calls and `assert` | argument checks at function entry | runtime | the entry condition held for this call |
| Java annotations plus static analysis | type annotations | compile-time analysis | nullness and type properties hold on all paths |
| Contracts for Java | expressions in annotations | runtime, bytecode rewriting | this call did not violate the contract |
| JML with OpenJML, KeY | annotation-style specifications | proof obligations handed to solvers or provers | holds for all legal inputs within the modeled scope |
| This article and the ones after | `requires`, `ensures` | the solver | holds for all legal inputs within the modeled scope, plus declared frame conditions |

So this series is not Design by Contract repackaged. The notation is the same and the positions are the same; what differs is the role the two statements play. Under Design by Contract they are runtime checkpoints and documentation for humans, covering the calls that actually happen. Under verification they are universal propositions for a solver to decide, covering every legal input — including the ones never executed. Change the role and the demands on how to write them change with it. The statements must be decidable logical formulas; prose and calls to external functions are unreadable to the solver. The footprint of side effects must be declared separately, or a callee that mutates global state invalidates proofs the caller already made. The standard of strength is different too: a loose runtime check merely misses violations, while a loose proof yields no conclusion and a tight one risks a vacuous pass. Each of these appeared earlier in this article, and engineering contracts mostly never require them.

Once the contract is written, the question falls to the tools. On what grounds does a tool decide a universal proposition that must hold for all legal inputs? The next article describes what the tools do: they do not directly prove an implementation correct; they prove that no counterexample can be found.

## Further reading

- Floyd, [*Assigning Meanings to Programs*](https://doi.org/10.1090/psapm/019/0235771) (1967) and Hoare, [*An Axiomatic Basis for Computer Programming*](https://doi.org/10.1145/363235.363259) (1969) — the origin of the precondition/postcondition notation.
- Meyer, [*Object-Oriented Software Construction*](https://bertrandmeyer.com/OOSC2/) — the full account of Design by Contract: preconditions, postconditions, invariants, and class invariants.
- Microsoft, [*Code Contracts (.NET Framework)*](https://learn.microsoft.com/en-us/dotnet/framework/debug-trace-profile/code-contracts) — the rare engineering facility pairing contracts with a static checker; the same documentation states the support ends with .NET 5.
