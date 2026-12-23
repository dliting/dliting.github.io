---
slug: nlang-0-9-0-embeddable-language
title: "NLang 0.9.0: Becoming an Embeddable Language"
date: 2026-10-13
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/167811737
  date: 2026-10-13
translated: 2026-12-23
---

NLang 0.9.0 is out. Together with the earlier 0.8.1 through 0.8.5, this round of iteration had one main theme: taking NLang from "a scripting language that runs well on its own" to "a scripting language that can live inside a C++ program". 0.9.0 removed the new keyword and tightened naming rules; 0.8.2 delivered the in-process embedding API; 0.8.5 completed the exception boundary; the remaining versions focused on syntax fill-ins and developer-experience polish. Let's walk through it by theme.

## 1. Object creation no longer needs new (v0.9.0)

NLang's class instances are all managed uniformly by the garbage collector; when creating an object there is simply no "which allocation strategy?" question to answer. new carries no type information and changes no semantics; there is no place in the language that needs it to distinguish "creation" from "invocation" — its entire reason to exist was making you type four extra keys. Swift, Go, Kotlin, and Python all made the same trade long ago; NLang is simply following suit.

With new removed, it reverts to an ordinary identifier, and object creation is carried by a set of more direct forms, several of which the old versions never had:

- **Constructor calls**: `Point(2, 3)` can appear in any expression position; across modules, write `shapes.Point(2, 3)`;
- **Direct-initialization declarations**: `Point p(2, 3);` — declare and construct in one, following the C++ spelling;
- **Brace initialization**: `Point{x: 2, y: 3}` — classes and structs without constructors are assembled by field name after the type name;
- **Array creation expressions**: `int[3]`, `Foo[n]` — the length may be a runtime value;
- **Fixed-length array declarations**: `int a[3];` zero-initializes the elements; `string s[n];` accepts a runtime length; `int b[100] = [7, 8];` supports partial initialization — the first two get values, the remaining 98 are dutifully zeroed;
- **Literals inferred from the target type**: `int[] a = {1, 2};`, `List<int> l = [3, 4];`, `Dict<string, int> d = {"a": 5};` — the bracket or brace spelling works with the target type to determine the container kind; empty containers are uniformly `{}`.

The old spelling is not demoted to a warning — it is a compile error, no transition period.

## 2. Variable names may not reuse type names (v0.9.0)

The motive for this restriction is thoroughly pragmatic: such declarations used to pass name resolution, and everything after that was luck — at best a wildly unrelated compile error, at worst a crash at runtime after a clean compile.

## 3. Runtime errors that can be caught and located (v0.8.5)

Previously, a failed `as` downcast surfaced as an internal virtual-machine error; try/catch at the NLang level could only stare helplessly. 0.8.5 turned it into the built-in InvalidCastException: catchable, with a readable message field, and constructible and throwable by user code — and, per 0.9.0's rule, constructing it requires no new. Failed casts now flow through the normal exception-handling path.

Locating errors got more direct, too. `(file:line)` references in nide's terminal output support Ctrl+click to jump to source; a new "Runtime Errors" tab lists every error and backtrace line from the run; double-clicking any of them jumps to the source. The backtrace itself was fixed as well: each frame now carries the real compile-time source file path, so multi-file projects are finally spared from staring at the same filename on every frame; an uncaught user throw at the top level now reports the exception's own message instead of a fixed "userthrow" text.

Additionally, `ncc --no-debug-info` strips per-statement debug information to shrink artifacts — the cost being that backtraces show `(file: ?)`, and breakpoints and stepping become unavailable. A good fit for release builds, and for any situation where you'd rather not put your line numbers on display.

## 4. Compound assignment to subscripts (v0.8.4)

Compound assignments with a subscript on the left — `arr[i] += v` and friends — arrived in 0.8.4. All three containers (arrays, List, Dict) support the five operations `+=`, `-=`, `*=`, `/=`, `%=`; members as base expressions (`h.a[i] += v`) and nested subscripts (`m[i][j] += v`) work as well, with the base and index guaranteed to be evaluated exactly once; for's update clause also accepts spellings like `i += 1`.

This release also fixed a compiler crash in Release builds: chaining a call onto a built-in method's return value — `a.length().toString()`, say — would crash ncc on the spot.

## 5. Language details normalized (v0.8.3)

Two spellings were unified.

**Array length moved from a property to a method**: write `arr.length()`, consistent with `string.length()` and the built-in containers; the property form `arr.length` is a compile error, no grace period.

**Function types now use the lowercase func keyword**: the only spelling is `func<Return, Params...>`; the old `Func<...>` spelling is a compile error, and Func reverts to an ordinary identifier; List and Dict keep their capitalized class names.

## 6. The C++ embedding API (v0.8.2)

This is the infrastructure of this round's "embeddable language" theme. `nlang::Interpreter` lets a host program load and run compiled .ncu/.npkg artifacts in-process; register host functions for scripts to call back; read and write data through typed value and container proxies (while a proxy is held, the underlying object is guaranteed a place in the GC root set — it cannot be collected mid-flight); uncaught exceptions in the script propagate as C++ exceptions; and script output can be redirected wholesale. The user manual gained an "Embedding NLang" chapter, and examples/embed_host is a minimal working host — copy it and it runs.

## 7. Getting and updating

- Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
- Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

The 0.8.1 through 0.8.5 releases are on the same releases page.

## 8. Summary

From 0.8.1 to 0.9.0, NLang's iteration has stayed on one through-line: lighter creation syntax, stricter naming rules, a more complete exception boundary, and a host interface in place. The language's positioning has not changed — a statically typed scripting language for embedding and automation. What has changed is that the foundations under that positioning have, over these releases, been laid slab by slab.
