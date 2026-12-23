---
slug: nlang-0-14-0-release-notes
title: "NLang 0.14.0 Released: Generics, Exceptions, and Debugging Polish"
date: 2026-12-25
series: NLang
lang: en
---

The 0.13.1–0.14.0 stretch of NLang brings: generics completed with type-parameter constraints, method-level type parameters, and generic structs; function values that capture variables; exceptions gaining `defer` and `catch` matching discipline; debug location moving to an out-of-band line-number table; diagnostics that now nominate candidates for members you failed to write. On the library side: a worst-case-linear regex engine, the `.npkg` package archive, dotted submodules in the standard library, and a tensor SIMD kernel layer.

This post walks each change by its underlying mechanism; the impact on existing code is concentrated in the upgrade notes at the end.

## 1. Generics: the middle road between erasure and generation

Generics have two mature approaches: Java-style type erasure, where one code body serves every instantiation — economical, but the runtime never knows the concrete type, and value types cannot specialize; and C++ templates, which generate code per instantiation — exact layouts, at the price of code bloat. NLang takes the middle: the function body is compiled once and shared, while layout and dispatch are synthesized at the instantiation point (see [Generic Implementation Insights (Part 1)](https://blog.csdn.net/DLite/article/details/170242246)).

0.14.0 fills in the three missing pieces: type-parameter constraints (0.13.19), method-level type parameters (0.13.20), and generic structs (0.13.21); instantiation info, `as` distinguishing instantiations, interfaces taking type parameters, and cross-module generics were already in place in the same wave.

**Type-parameter constraints.** A type parameter can declare an admission set after its name, spelled as either a family keyword (`number`, `ordered` — both thereby reserved words) or the name of a class or interface. The constraint is checked against the type argument at the instantiation point, and inside the function body it unlocks the corresponding operators and members. Without a constraint, writing `a + b` on a bare `T` is a compile error, and comparing requires an `as` to a concrete type first; with a constraint, the compiler remembers what `T` must be for you. The error lands at the position where the type argument is written, and tells you where the constraint was declared — matching C++20 concepts and Rust's trait bounds.

```
class Sum<T: number> {
    public T a;
    public T b;
    public Sum(T x, T y) { a = x; b = y; }
    public T add() { return a + b; }
}

Sum<string> s = Sum<string>("a", "b");
```

```
sum.n(line 8, char 1): Error: the type argument "string" does not satisfy the constraint "number" of the type parameter "T" of "Sum" (the constraint is declared at sum.n:1).
```

Constraints can be written as `&` conjunctions, with unsatisfied clauses reported one by one; the `ordered` family includes enums, compared by their underlying integers; the `number` family includes bitwise operations, and floating-point instantiations come without them, routed through a catchable error channel.

**Method-level type parameters.** Member methods and free functions alike can declare their own type parameters after their name, independent of the owning class. Out-of-bounds cases the compiler cannot intercept are backstopped by a runtime guard: before a literal takes part in an operation on `T`, the virtual machine first checks whether it is representable as this instantiation's kind; if not, it throws `DomainException`, and the addition never executes.

**Generic structs.** Value types can enter generics now:

```
struct Pair<K: ordered, V> {
    public K first;
    public V second;
    public Pair(K a, V b) { first = a; second = b; }
}

Pair<string, int> p = Pair<string, int>("answer", 42);
// p.first < "b" holds: K: ordered lets the string key use <
```

Generic structs have no runtime shape of their own: each instantiation point synthesizes one concrete layout line from the type arguments, deduplicated by canonical spelling, so the same instantiation is the same line from any module. The constructor body is compiled once; field access resolves unit offsets through the layout table. 0.13.21 changed layouts to unit granularity: 8-byte kinds occupy two units, everything else one. Fields can only hold instantiations closed by the arguments — in `Pair<T, int>`, `T` still being open is rejected at the declaration site. The full mechanism is in [Generic Implementation Insights (Part 5)](https://blog.csdn.net/DLite/article/details/172810280).

## 2. Function values: lambda and shared capture

`(x) -> x + base` is NLang's way of writing a lambda (0.13.10); the type is `func<Return, Params...>`. Captured outer variables move to heap storage: the outer scope, the closure, and any other closure capturing the same variable all see the same variable. This is shared capture, not capture-by-copy — behavior close to JavaScript's, the opposite of C++'s `[=]`.

```
int base = 10;
func<int, int> add = (x) -> x + base;
int r1 = add(5);            // 15
base = 20;
int r2 = add(5);            // 25, the closure sees the new value
```

Under the same theme there was also a subtraction: `out` parameters retired (0.13.9), replaced by `&` reference parameters — writable on locals, parameters, returns, and in `foreach` positions.

## 3. Exception discipline: defer, catch alternatives, first-throw snapshot

Resource cleanup has three traditions: Java's try/finally, C++'s RAII, and Go's defer. NLang takes the third (0.13.23): `defer call();` places the registration right beside the resource acquisition; the arguments are frozen at execution time, the calls run in reverse order at block exit — and they must run to completion on normal completion, `return`, `break`/`continue`, and on exceptions passing through. `catch` supports type alternatives and `when` filters: hitting any of the listed types claims the clause, with the parameter bound to the least common ancestor; `when` is evaluated after the type match, before unwinding.

```
defer io.print("third");
defer io.print("second");
defer io.print("first");
try {
    throw ParseError("12x");
} catch (DomainException | ParseError e) when (false) {
    code = 1;
} catch (Exception e) {
    code = 2;
}
```

This prints `code: 2`, followed by `first`, `second`, `third`: the first `catch` matched on type but was vetoed by `when (false)`, and the deferred calls ran in reverse order.

An exception object takes its call-stack snapshot at first throw, and rethrows do not overwrite it: when the exception is reported several layers away, it says where it was thrown from, not where it was caught; the failure of a cross-context await reports the task's own stack. This matches the JVM's timing of filling in the stack trace at construction.

**Unboxing failure became catchable.** When `o as string` hits a type mismatch, what used to be a host-layer death is now a thrown `InvalidCastException`:

```
Runtime error: InvalidCastException: NLang VM: invalid unbox - expected string, got int
Backtrace:
  at unbox.main (unbox.n:3)
```

**Dedicated exit code 101.** Uncaught exceptions and runtime errors exit with 101 uniformly; `main`'s `return 1;` is still 1 — scripts can tell "I returned nonzero" from "I crashed".

`defer`'s exactly-once was once breakable (fixed in 0.13.22): when a `return` crossed multiple `defer` regions and a deferred call threw midway, stale block markers stayed on the stack, the exception handler unwound only one level, and outer cleanup was silently skipped. The failure shape is "executed too little" — much harder to test than "executed too much".

## 4. Debug location: the line-number table replaces anchor instructions

To answer "which source line is this bytecode on", there are two mechanisms: put location info in the instruction stream, inserting a recording instruction before every statement, paying a decode tax on every execution; or put it out of band, with an offset-to-line table — the JVM's LineNumberTable and DWARF's `.debug_line` are of this kind. NLang used to be the first kind (the `OP_DebugInfo` anchor); since 0.13.22 it is the second.

Every function carries, after its bytecode, an offset-sorted table of (offset, line) pairs; breakpoint binding, stepping, backtraces, and the `; line N` annotations in `ndisasm` all resolve through it.

```
function loop.main (frameSize=104, params=0, returnType=i32, file=loop.n)
  bytecode:
    000e: const_i32 1 ; line 5
    001c: var_local 96 ; line 5
    0036: var_local 88 ; line 6
    004e: var_local 96 ; line 5
    0068: jump ->001c
```

`; line N` is the table's rendering, not an instruction. Source line 5 is the loop head: initialization, condition check, and increment each get an entry point, three positions all belonging to line 5, and the `jump ->001c` back-edge also falls under that line. Set a breakpoint on line 5 and all three positions will stop.

The checkpoint went from "encountering an anchor instruction" to an arrival check in the dispatch loop: in debug builds every landing offset walks the table, so loop back-edges and empty loop bodies are on par with ordinary statements; this variant engages only when the debug front end is present — normal runs pay nothing. The line-number field widened from 16 to 32 bits, so files beyond 65,535 lines no longer report wrong lines. `--no-debug-info` compiles unchanged instructions with an empty table; backtraces show `?`.

Breakpoint resolution is covered in [Debugger Implementation (Part 2): Parsing and Binding Breakpoints](https://blog.csdn.net/DLite/article/details/172712334).

## 5. Diagnostics: nominating candidates for members you failed to write

When a name fails to resolve, saying just "it doesn't exist" is not enough — say "where it is". Clang and rustc call this tradition "did you mean". Two modules each have a `Holder`; `deepTotal` lives only on the submodule `tm.deep` copy, while the program reaches for the member through the root module's qualification:

```
import tm;

int main() {
    int ok = tm.Holder.total;
    return tm.Holder.deepTotal;
}
```

```
member.n(line 5, char 22): Error: Cannot resolve the field: deepTotal.
member.n(line 5, char 12): Error: (note: "deepTotal" is a member of type 'Holder' in module 'tm.deep'; write 'tm.deep.Holder.deepTotal' and add 'import tm.deep;' (or 'import tm.*');)
```

The note gives everything in one step: the correct spelling, plus the import to add. Candidates come only for members that a qualified spelling can genuinely reach — a class's static fields and static methods, enum constants, an interface's constants and static methods; types failing visibility, instance members, and constructors produce no candidates. There are two sources for candidates: with source at hand, scan the source; with only the artifact, enumerate the declaration surface — a `.npkg` package without sources can still be nominated.

## 6. Regex: a worst-case-linear engine

PCRE-style engines probe matching paths one by one; crafted inputs can degrade an ordinary pattern into exponential time — that is where ReDoS comes from. Google's RE2 switched to directly simulating the automaton, worst-case linear in input length, at the cost of rejecting back references and zero-width assertions. Go's regexp belongs to the same family, and NLang's `regex` package (0.13.7) follows this line, supporting named groups, lazy repetition, anchors, and replacement templates.

Rejected constructs are not silently read as plain text; they throw at pattern-compile time, naming the reason and the byte offset:

```
Regex re = Regex("(a)\\1");
```

```
Runtime error: RegexException: regex: back references are not supported at byte 4 of pattern
```

The regex parser is itself written in NLang — in the intermediate frames of a backtrace you can see the standard library source `regex/parser.n`. Three guards — nesting depth, program size, repetition counts — keep hostile patterns from exhausting memory. The same release added the bitwise operators `& ^ | ~` with compound assignment.

## 7. Library, distribution, and tooling

**The `.npkg` package archive (0.13.12).** Third-party libraries ship as a single archive: the compiler resolves imports through the member table, and at runtime the units inside the archive are linked and loaded as images; native DLLs that come with an archive unpack into the user's package cache. The standard library itself splits into 13 domain packages.

**Dotted submodules (0.13.18).** Seven oversized source files were split into dotted multi-module packages, like `tensor.kernel` and `http.wire`; the language side gained package-level `protected` to match — sibling modules inside a package can reach each other, outsiders cannot. Some names changed spelling; see the upgrade notes.

**A pure-source HTTP stack (0.13.5).** HTTP/1.1 is written in NLang source on top of the `net` package — not a line of its own native code; the `web` service framework is built on it.

**Tensor SIMD kernels (0.13.7).** Behind the `tensor` package stand array operators and SIMD kernels dispatched by CPU tier. The MNIST multilayer-perceptron example was rewritten to the operator surface — not a single element-wise loop left in the training loop: end-to-end went from 9.60 seconds to 1.71; numpy is 0.96 on the same load.

**NIDE navigation (0.14.0).** F12 jumps to declaration, Shift+F12 lists references, F2 renames — provided the current file passes parsing and semantic checks on its own.

0.14.0 also reviewed the merged-in dev-line code (0.13.18 through 0.13.24).

## Upgrade notes

1. Rebuild everything: 0.14.0's artifact format is NCU 2.36; 2.35 and earlier images are rejected by the loader.
2. `out` parameters retired, replaced by `&` reference parameters — writable on locals, parameters, returns, and in `foreach` positions.
3. Some standard library names changed spelling: `tensor.add` became `tensor.kernel.add`, `http.HttpParser` became `http.wire.HttpParser`, and the HTTP client moved into `http.client`.
4. Uncaught exceptions exit with 101; tests written against status 1 need updating. `main`'s return value still passes through unchanged.
5. Unboxing failure now throws a catchable `InvalidCastException` — code relying on the old crash behavior needs review; the class downcast of `null` remains a host-level failure.
6. Struct layouts changed: 8-byte fields occupy two units. Structs persisted in fixed layouts or exchanged across processes must be recompiled on both ends.
7. Patterns with back references or zero-width assertions throw `RegexException` at construction; to escape whole spans of text, use `regex.error.quoteMeta` — you will need `import regex.error;`.
8. `number`, `ordered`, and `typeName` are reserved words and cannot be used as identifiers.

## Repository and downloads

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

The above corresponds to NLang 0.14.0; earlier versions are on the releases page.
