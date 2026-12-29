---
slug: verification-02-is-assert-enough
title: "Foundations of Program Verification (Part 2): Where Assertions Sit and What They Prove"
date: 2026-12-28
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173204695
  date: 2026-12-28
translated: 2026-12-29
---
The question this article answers is concrete: since tests cannot cover every input, is it enough to write a few more assertions inside the function? It is not. A runtime assertion certifies one execution, a static assertion certifies one piece of code, and a contract promises a universal relation between input and output. Of the three, only the contract travels between functions as a reusable proof step. Below, first how far each kind of assertion reaches and why neither can state a relation between functions; then what a constraint gains when moved onto the signature, how build configuration changes an assertion's effect, and where assertions still earn their place.

The usual story goes like this. During review someone notes "this function's length field could exceed the cap, add an assertion," and the author adds one line at the top of the function. Tests pass, review passes. Six months later the same out-of-bounds shows up in production. That assertion does not exist in the deployed binary — the release build stripped it entirely; and even where it is kept, the path on which the violation happens never reaches it.

## 1. A runtime assertion only covers the execution that reaches it

Back to the question, the first layer to look at is the runtime assertion. It answers for a single execution, and the range it covers is set by the path that execution actually took.

A runtime assertion is evaluated every time execution reaches it, and it answers for that execution alone. If an input never walks to that line — a branch not taken, an early return — it performs no check at all. C's `assert` and Java's `assert` are both of this kind.

So the scale of testing never changes its coverage. Passing every sample only says these inputs did not trigger the problem; the defect sits in the inputs never executed. Coverage cannot patch this either, because it measures statements and branches, not the input space.

## 2. A compile-time assertion sees code, not data

Since runtime assertions are hostage to the execution path, moving the check to compile time looks like a natural idea. The road is real, its reach is narrow, and the travelers are static assertions: C11's `_Static_assert`, C++11's `static_assert`, D's `static assert`, Rust's `assert!` in a constant-evaluation context, and Zig's checks with `@compileError` inside `comptime` blocks all belong here. The condition must be a constant expression; if it fails, compilation fails; if it holds, no code is generated at all.

Constant expressions draw the line around what is decidable: the size and layout of a type, relations between constants, properties of template arguments. For example, `static_assert(sizeof(Header) == 16)` catches someone changing the struct's size, but cannot catch a runtime length field over its cap.

## 3. Neither kind can state a relation

The real limit of assertions is composition. To see it, first introduce a notation `{P} f {Q}`, read "if precondition `P` holds before the call, then postcondition `Q` holds after function `f` executes." This is a Hoare triple, the standard form for describing function behavior. It states partial correctness only; whether `f` terminates is argued separately.

With this form, the verification results of two functions merge. If `{P} f {Q}` and `{Q} g {R}` both hold, then `{P} f; g {R}` holds, where `f; g` means running `f` and then `g`. The inference is the sequencing rule, and compositional verification rests on it.

In real composition, one function's postcondition rarely matches the next function's precondition verbatim, and the consequence rule closes the gap: preconditions may be strengthened, postconditions weakened. Weaken a postcondition and the next function cannot use it; strengthen it and it becomes hard to verify. That trade-off is the core of contract design.

An assertion cannot state such a `Q`. The difference is not the form but what appears in the proposition. An assertion can be written as a triple, say `{true} assert(P) {P}`, but it is a statement about a single execution: a runtime assertion can only take the values of the current run, has no notion of prior state, and cannot relate a return value to an argument; a static assertion evaluates at compile time, with no input data to look at. A hundred functions each run once with every assertion passing says only that those hundred executions triggered no problem; no conclusion about the composition of calls follows.

A contract can serve as `Q` because its clauses are relational statements. `requires x < 255` constrains the argument; `ensures result > x` relates the return value to the argument, where `x` here means the argument's value at the moment of the call; if the function rewrites heap state, the postcondition uses `old(expression)` to refer to the value from before entry. The formal parameters appear in the clauses as free variables, bound to no particular execution. Taking all legal inputs as the range of that free variable, a clause is itself a universal proposition, which is why it can be quantified, reused, and proved.

Figure 1 sets the two situations side by side: on the left assertions are each true yet never chain together; on the right contract clauses serve as premises for the next step.

![Figure 1. True assertions that never form a chain; only contract clauses with free variables pass results on](/assets/img/verification-02-is-assert-enough/fig-02-composability-en.png)

*Figure 1. Runtime assertions can each be true and still never form a complete proof chain. A contract clause, carrying its free variables, hands one function's promise to the next function as its premise.*

There is a second class of interface constraint that an assertion can at best check once for one execution, never turn into a promise to the caller. A function commits to "modify only these locations; everything else passed in stays unchanged." Such constraints are frame conditions, and they state what does *not* happen. A runtime assertion can snapshot memory and diff the other objects, but that holds for this execution and these objects only; it does not generalize to all legal inputs and cannot be reused by callers. A static assertion cannot see runtime state changes at all. Without a frame condition, callers must assume every object may be modified, and no fact known between two calls survives.

## 4. Placement decides who can read it and who can use it

The first three sections were about force: how many inputs an assertion covers, whether its result can be reused. This section is about position: who can read the constraint. Together the two decide a constraint's real scope.

An assertion inside a function body is invisible to callers. A caller reading only the header does not know the implementation contains `assert(x < 255)`, and static checkers cannot judge the requirement at call sites. A static assertion can be written into a header where includers read it, but it states a property of this code, not a requirement on the caller.

The same constraint placed in different positions buys different capability. `x < 255` on the first line of a function is a debugging aid; written into the function's signature it becomes part of the interface. Callers can read it, call sites can check it automatically, and tools can verify it together with the implementation — and when static verification passes, its scope is all legal inputs instead of one execution. It also does not vanish with a build-configuration switch, while a runtime assertion can be switched off entirely in a release build.

Position also decides what the constraint is on each side of the call. The same precondition is an obligation to prove at the call site, and a fact to use directly inside the called function's body. An assertion has no such double life; it acts only inside the body.

| Device | Checked when | What it covers | Visible to callers | Production cost | Where problems surface |
|---|---|---|---|---|---|
| tests | when tests run | the selected samples | no | none | CI |
| runtime assertion | when the line executes | one execution | no | yes | production |
| static assertion | at compile time | compile-time decidable conditions | no, it constrains the code | zero | the build |
| contract | statically at write or build time, optionally also at runtime | all legal inputs when verified statically | yes | can be zero | before commit (with runtime checks, same as assertions) |

The last row is the one that matters most in this table. However capable the first three are, their conclusions cover only one execution or one piece of code; only the contract row covers all legal inputs. That coverage is not free: whoever writes a contract must first write out the specification.

## 5. Build configuration, side effects, and stated assumptions

A runtime assertion's fate follows the build configuration. C's `assert` disappears entirely once `NDEBUG` is defined; Java's `assert` is off by default and needs `-ea`, and when off the expression is not even evaluated; Go has no built-in assertion, which the official FAQ says is a deliberate trade-off; Rust splits the idea into two macros, `assert!` always live and `debug_assert!` inactive in builds that disable debug assertions. Static assertions ignore those switches, at the price of never constraining runtime data.

Runtime assertions are not free, least of all inside hot loops. Harder to trace than the cost is the side effect. If the assertion expression contains a call or an assignment — `assert(next_offset() > 0)` — disabling assertions cancels that call too, and program behavior changes in a way that looks unrelated to the original problem.

Turning assertions off costs more than a lost check. The same bad data enters two builds: the one with assertions aborts immediately; the one without carries on in an illegal state, and by the time it fails, the scene and the root cause are far apart. The trouble with using assertions for input validation is exactly this: an input the interface should have rejected is deferred to failure deep inside the implementation.

`assume` in verification tools is often lumped together with assertions, but the two take opposite attitudes toward premises. `assume` states a premise without checking it; if the premise is false, the conclusions after it are void, and the built-ins compilers provide carry the same risk. An assertion checks the premise and aborts on failure. Treating an assertion as an optimization hint confuses precisely these two things.

## 6. Where assertions still belong

Runtime assertions are cheap, immediate, and tool-free, and remain the right tool for local properties of the form "the intermediate state here must hold." Static assertions answer at build time and suit "this kind of code shape should not appear." Both share the same limitation: each acts at a single program point, and neither can become an agreement on the interface.

To make a constraint hold for all legal inputs, it has to move onto the interface. What belongs in the two positions on the signature is left to the article on preconditions and postconditions.

## Further reading

- Hoare, [*An Axiomatic Basis for Computer Programming*](https://doi.org/10.1145/363235.363259) (1969) — the axiomatic treatment of assertions, eight pages in full; the triple and the sequencing rule in section 3 both come from it.
- Reynolds, [*Separation Logic: A Logic for Shared Data Structures*](https://doi.org/10.1109/lics.2002.1029817) (2002) — the frame rule of separation logic is the inference basis for frame conditions, explaining why parts disjoint from the modified region keep holding; specifications usually write such constraints as `modifies` or `assigns` lists.
- The language standards show the line directly: in the [C11 standard draft](http://www.open-std.org/jtc1/sc22/wg14/www/docs/n1570.pdf), `_Static_assert` and `assert` live in separate parts, one evaluated at compile time, the other at run time.
