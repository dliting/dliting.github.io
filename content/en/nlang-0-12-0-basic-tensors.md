---
slug: nlang-0-12-0-basic-tensors
title: "NLang 0.12.0: Basic Tensor Support"
date: 2026-11-18
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170976511
  date: 2026-11-18
translated: 2026-12-24
---

What this release polishes most is arrays and numerical computing: the multidimensional array goes from "a contiguous block of storage plus a length" to a type whose shape you can declare, whose rank you can query, and whose mistakes the compiler can catch; and a tensor library arrives, with the common operations provided as a set — addition, subtraction, multiplication, division, sum, dot product, matrix multiply, transpose, and reshape each get an interface, so you no longer have to write the loops yourself.

Low-level execution moves to native functions (functions precompiled in C++ that process a whole element buffer in one batch), and speed comes along for the ride: a 128×128 int matrix multiply runs more than 100× faster at best. This post goes through the changes in order: types, shapes, operations, the underlying conventions, and other changes.

## 1. Complete type information for arrays

An array used to be just a value: a contiguous block of storage and a length, indexable by subscript, but knowing nothing about how many dimensions it had.

Now it records its rank (the number of axes) and the length of each dimension, and the elements are stored immediately after that, in row-major order. Declarations are written `int[,]`, and subscripts use commas too; in numerical computing this kind of multidimensional array is usually called a tensor, and that is exactly the meaning behind the package name `tensor`.

```
import tensor;
import io;

int[,] m = [[1, 2], [3, 4]];
int[,] doubled = tensor.add(m, m);
int picked = doubled[1, 0];
io.print("picked = ${picked}");     // 6
io.print("rank = ${m.rank()}");     // 2
io.print("shape = ${m.shape()}");   // [2, 2]
io.print("length = ${m.length()}"); // 4
```

Save the example as `demo.n` and run it with `nlang demo.n`; `${}` is string interpolation, and `shape()` returns an array of the per-dimension lengths.

The three members each answer one question: `rank()` returns the rank, `shape()` returns the length of each dimension, and `length()` returns the total number of elements — 2, `[2, 2]`, and 4 in the example.

Iteration and printing follow the shape: `foreach` proceeds in last-dimension-fastest order — read the first row, then the second — matching NumPy's row-major convention; printing nests by rank, so a 2D array still comes out looking two-dimensional. A rank-1 array is just a one-dimensional array; no separate rules are needed.

The type information travels with the value: an array can be declared, passed as an argument, returned, and put in a container, and signatures carry across module import and export; an array value taken out of a container can call these members directly. Only something you can declare, pass around, and store deserves the name first-class type.

## 2. Shapes pinned down at compile time

Now that an array's shape is part of its type, mistakes should be reported at compile time instead of crashing halfway through a run.

Initializers therefore have to be rectangular: the nesting depth equals the rank, and every row at the same level has the same length. `[[1, 2], [3]]` is rejected, with a diagnostic saying the rows must all have the same width. This trades a syntactic restriction for a check you can be certain of — the cost is no jagged arrays; the payoff is one uniform layout, a contiguous element buffer, and a shape that already holds at compile time.

The compile-time rule applies only to initializers made entirely of literals. Once an entry above the leaf level is an expression, it passes as long as it yields an array of exactly one lower rank. The first row pins the inner dimensions' widths at run time; a later row whose width disagrees raises a catchable exception carrying the level and both widths; a `null` row raises `NullPointerException`. What static analysis can pin down is checked statically; what it cannot is checked at run time — failures are reported clearly on either path.

The rank limit also goes from 8 to 64, aligning with NumPy 2.0's `NPY_MAXDIMS`: tensors that exist in the ecosystem should not run into an arbitrary ceiling. This limit is defined exactly once in the source, and both the parser and the virtual machine's buffers derive from it.

## 3. A complete set of numerical operations

Once arrays can state their own shape, operations can be defined over whole blocks — no loops for the caller to write.

The `tensor` interfaces fall into four categories by purpose:

| Category       | Functions                                            | Notes                                                                                                                    |
| -------------- | ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| Elementwise    | `add`/`sub`/`mul`/`div`                            | Overloaded under one name, one implementation per element type                                                             |
| Reduction      | `sum`/`max`/`min`/`mean`/`dot`                     | `mean` always returns double; integer `dot` accumulates in 64 bits; the sum-family lays the whole block out flat in row-major order first, then reduces — the order after `flatten` |
| Shape          | `transpose`/`flatten`/`reshape1` through `reshape8` | Shape changes only; the total element count never changes                                                                 |
| Matrix multiply | `matmul`                                           | Two-dimensional; accumulates in a cache-friendly row order; integer overflow wraps in two's complement; floating point follows IEEE |

Most interfaces overload on argument type, with exact match taking precedence over widening: in `arange(0, 10, -3)` all three arguments are int, so it returns `int[]`; pass long arguments if you want long elements. The return type follows the element type, with `mean` the exception — it always returns double, so integer averages are never truncated. The shape family is a different story: the return type itself carries the rank, so overloading alone cannot tell the cases apart; the result is `reshape1` through `reshape8`, one tier per target rank, and inside each tier there is still one implementation per element type.

Error semantics reuse the language's existing exception family: a null reference raises `NullPointerException`, a negative length raises `IndexOutOfBoundsException`, integer division by zero raises `DivByZeroException`.

These operations are implemented as native functions, which brings one rule of thumb: only a whole batch handed to a single call pays off, and the gains are obvious at thousands of elements and up; for small arrays the call overhead is on par with an interpreter loop, so just write the loop. The table below is a measured comparison of three kinds of bulk operations:

| Operation             | Baseline                        | Implementation: native function | Time ratio |
| --------------------- | ------------------------------- | ------------------------------- | ---------- |
| Elementwise addition  | interpreter, elementwise        | `tensor.add`                    | about 49×  |
| Dot product           | interpreter, elementwise        | `tensor.dot`                    | about 117× |
| 128×128 matrix multiply | interpreter, triple nested loop | `tensor.matmul`               | about 107× |

All three rows are bulk calls, and the multiplier moves with how much work happens inside one call: it is usually higher at larger sizes and falls back toward 1× for small arrays. Every row is an end-to-end timing comparison of the interpreter against native code on the same machine with the same input: elementwise addition and the dot product come from `tests/bench/tensor_stage1_bench.py` (double elements), the matrix multiply from `tests/bench/tensor_stage3_bench.py` (128×128 ints).

## 4. The underlying conventions behind these operations

With the operations in native functions, several memory and interface conventions had to be settled first — otherwise the same array would see different data at the script layer and at the native layer.

**Bounded creation.** When only the caller decides the element count, there is no ceiling to lean on: 1.1 billion 8-byte elements, say, overflow the byte-count length metadata in int32 and wrap around inside the allocator. Creation points now validate first: a negative length or more than 100 million elements raises a catchable `IndexOutOfBoundsException`; 100 million is the guard limit chosen to fit the length metadata.

**`INT32_MIN` divided by −1.** This is the edge case of integer division: on x86, `idiv` raises a hardware overflow exception for `INT32_MIN / -1` and kills the process outright. A divisor of −1 now goes through the unsigned channel and wraps in two's complement; `MIN % -1` yields 0.

**ABI version check before initialization.** When a module was incompatible, the rejection came only after its whole initialization had run, leaving pointers in the registry aimed at a library about to be unloaded; the version-check function now runs before any initialization, and that ordering is a hard requirement.

**Stride travels inside the array descriptor.** An array descriptor is the structure recording the rank, the per-dimension lengths, the strides, and the base address of the element buffer. The early layout kept strides in a scratch area shared by every descriptor: a second live descriptor overwrote the first, which then computed its subscripts against someone else's memory; with strides carried by the descriptor itself, this kind of overwrite no longer happens.

All four point at the same thing: the script layer and the native layer must obey one shared set of data and interface conventions, or the same array will diverge in behavior between the two sides.

## 5. Other changes

This release completes the language specification; its clauses can be cited as §0 through §22. The manual says how to use the language, the specification says what it is — where array-shape semantics are written down, the answer is the corresponding clause of the specification.

The same release also made one structural change: the built-in classes were rewritten as ordinary source declarations. `Object`, `Thread`, `Mutex`, `Semaphore`, and the exception family moved into the prelude first (the source package shipped with the compiler and automatically imported into every build); `List`, `Dict`, `Channel`, and `Future` then followed, changing from implicit built-in classes into the unified way that ships `.n` interfaces as ordinary source declarations. `Channel` and `Future` therefore became reserved type names, and in exchange gained named arguments, the method surface inherited from `Object`, and a construction spelling identical to ordinary classes.

Concurrency features were rounded out as well: two non-blocking failure queries, `thread.isFailed` and `thread.failure`, were added, and suspension is now possible inside reentrant evaluation — details are in the *Implementing a Concurrent Language* series. A few fixes also landed: floating-point division by −0.0 losing the sign bit and silently producing −inf.

## References

The concurrency and runtime mechanisms this post touches on are covered in the *Implementing a Concurrent Language* series:

- [Part 1](https://blog.csdn.net/DLite/article/details/169451720)
- [Part 2](https://blog.csdn.net/DLite/article/details/169552814)
- [Part 3](https://blog.csdn.net/DLite/article/details/169618102)
- [Part 4](https://blog.csdn.net/DLite/article/details/169735225)
- [Part 5](https://blog.csdn.net/DLite/article/details/169837599)
- [Part 6](https://blog.csdn.net/DLite/article/details/169937936)
- [Part 7](https://blog.csdn.net/DLite/article/details/170124784)
- [Part 8](https://blog.csdn.net/DLite/article/details/170183969)

## Getting and updating

- Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
- Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

The above corresponds to NLang 0.12.0; later versions may adjust it. Every release from 0.11.1 onward is on the releases page.

## Closing

What this release fills in is "usable": arrays have a complete type, the common operations have interfaces, and shape problems surface at compile time. The speed came along as a side effect of these changes, not as their purpose.

Coming releases will keep extending the multidimensional-array and tensor layer: `string` and the class-form arrays move to source declarations in the prelude, and user generics get filled in.
