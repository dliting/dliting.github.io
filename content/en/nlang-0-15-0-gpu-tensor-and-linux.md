---
slug: nlang-0-15-0-gpu-tensor-and-linux
title: "NLang 0.15.0 Released: GPU Tensor Backends and the Linux Port"
date: 2027-01-01
series: NLang
lang: en
---

The updates from NLang 0.14.1 to 0.15.0 concentrate on two threads.

The first is a device backend for tensor computation: a new CUDA backend moves tensor operations onto the GPU, with no change to the program text, and machines without a GPU still compute on the CPU. Around the same device abstraction, the tensor operations gained a batch of capabilities: element-wise comparisons that produce masks, selection by position list, stable sorting and dedup-with-counts, scatter-add, slice writes with compound updates on views, and batched matrix multiply. Negative subscripts now work in every subscript position in the language; stream orchestration with private random-number windows makes multi-stream concurrent programs immune to execution interleaving — seed once and the result replays byte for byte.

The second is the Linux port: compiler, virtual machine, debugger, standard library, and IDE are all available.

The language itself gained a batch of changes as well: a new `is` type test, default struct rendering, and string interpolation that accepts expressions; at the same time several rules were tightened — enums are no longer integer types, overriding must say `override`, direct initialization is retired, and subscripting a type that cannot be subscripted is now rejected at compile time.

Sections 1–3 cover the device backend and tensor operations, section 4 the Linux port, and sections 5–6 the language and the libraries. How to migrate the breaking changes is concentrated in the upgrade notes at the end.

## 1. Device backends: swap the plugin, not the program

Running tensor computation on a GPU, the kernel itself is not the hard part; the hard part is how one program serves both kinds of machine, with and without a GPU. The mainstream answer is layering: the core runtime knows only a unified device interface, and everything vendor-specific becomes a swappable back end. PyTorch puts this layering in a dispatcher, ONNX Runtime calls it execution providers; NLang makes the entire backend a plugin library.

**Plugin architecture (0.14.1).** The CUDA backend is a standalone dynamic library (`nlang_tensor_cuda.dll` on Windows, `.so` on Linux), and construction, element-wise operations, reductions, and matrix multiply all execute on the device through it. The host runtime never links a GPU driver, so an install without the plugin runs on a GPU-less machine with no configuration at all. Onboarding another class of accelerator later (ROCm/HIP, say) means dropping a new plugin library into the same directory; the core code does not change.

**Backend selection.** `nvm --tensor-backend=NAME` and the environment variable `NLANG_TENSOR_BACKEND` accept four values — `cpu`, `mirror`, `cuda`, `auto` — and the command-line flag outranks the environment variable. `mirror` is a self-check back end that simulates device semantics over host memory, used to verify the device-independent contracts on machines with no GPU. The default is `auto`: probe the installed device back ends, take the first one whose driver starts; when none is usable, fall back to `cpu` silently.

Naming `cuda` explicitly while the plugin is absent fails fast without falling back, exiting before the program begins. A misspelled value behaves differently along the two paths: the command-line flag refuses to start outright, while the environment variable prints one warning to stderr and then continues on `cpu`. The example below uses POSIX shell:

```
$ nvm --tensor-backend=cud backend.ncu
nvm: invalid --tensor-backend value 'cud' (cpu|mirror|cuda|auto)

$ NLANG_TENSOR_BACKEND=cud nvm backend.ncu
tensor: unknown backend 'cud' — running on cpu
```

`tensor.device.backend()` reports the name of the backend actually in effect, so a program can confirm which backend it got and avoid the case where `auto` falls back to CPU with nobody noticing. Since 0.14.25 the Windows installer ships the plugin by default, and the plugin is loaded only when `auto` selects `cuda`; on a GPU-less machine the driver probe fails and the plugin never enters the process, so one installer serves both kinds of machine.

**Residency.** The first question in GPU programming is which side of memory the data sits on: host memory is addressed by the CPU, device memory can be accessed directly only by kernels, and the side an array lives on is its residency. With a device backend active, arrays of the four numeric element kinds `int`, `long`, `float`, and `double` are built directly on the device; `byte`/`ubyte` arrays are I/O buffers and always stay in host memory.

`tensor.device.toDevice(a)` and `tensor.device.toHost(a)` explicitly move a copy; when the residency already matches they return the array itself instead of a new copy, so writes through the return value show up on both sides. Both functions may be called unconditionally. An operand whose residency disagrees enters kernel computation and throws, naming the state on each side and the transfer still owed.

**Asynchronous execution.** A device operation enqueues its kernel and returns immediately; a chain of operations becomes a pipeline instead of paying one synchronous wait per operation. Results are guaranteed ready at observation points: element access, printing and serialization, `toHost`/`toDevice`, and scalar reductions. Errors such as integer division by zero, gather's negative index, and oneHot's out-of-range label value are unaffected by queueing and still throw synchronously at the operation, with the same exception classes and messages as the host path.

Accessing a device-resident array means every subscript access crosses the device boundary to move a single element (the same semantics as PyTorch and CuPy), so hot loops should be written as tensor operations rather than element loops. `examples/mnist_mlp` device-side training went from 10.7 seconds to 3.0 (two consecutive timings on the same machine, a 3.6x gain); the host path is bit-for-bit unchanged in result, and its timing is the same as before the device backend existed (1.52 seconds).

**State and error contract (0.14.4).** The six device hooks (allocate, zero, free, upload copy, download copy, synchronize) return a vendor-neutral status record whose state is one of ok, out of memory, bad index, division by zero, or fault, accompanied by the offending unit and a static explanation provided by the vendor. Vendor error codes never cross the shared header; the virtual machine translates failed states into the corresponding language exceptions at the call site, and the mapping from state category to exception family lives in one place.

A fault that cannot be reported while executing (a free failure during garbage-collection sweep, say) goes into a sticky register; every later observation point drains it first, then performs its own action, so faults are never silently dropped. Before 0.14.4 there was a window where a failure was lost: if a transfer failed and the program afterwards only printed, the fault disappeared. That window is now closed.

**Memory allocation and transfer (0.14.5).** The hand-written device memory pool is gone, replaced by CUDA's stream-ordered allocator `cudaMallocAsync`/`cudaFreeAsync`: requests and releases enter the stream queue and stay ordered like kernels, and reuse within one queue is guaranteed by the driver's own serialization. The hand-written pool once misread the NULL from `cudaMalloc(0)` as out of memory; that class of problem vanished with its removal. Whole-array transfers above 64 KiB (`toDevice`/`toHost`) ride a side stream, overlapping with the kernels already queued on the compute stream; event handshakes preserve the consumption order.

## 2. Tensor operations: element-wise loops no longer necessary

In NumPy, `a > 0` produces a boolean mask, `a[a > 0]` is boolean filtering, and taking values by an index list is gather. Three spellings with similar names and different semantics, and mixing them up is a common source of errors. NLang interprets masks uniformly as position lists — worth keeping in mind when reading this kind of code. The snippets in this section assume `io` and `tensor` with its submodules imported.

**Comparison operators produce masks (0.14.2).** On numeric arrays, `==`, `!=`, `>`, `>=`, `<`, and `<=` compare element-wise and produce an int 0/1 mask; either side may be a scalar. `tensor.kernel.sum(a > 0)` counts the positive entries, `tensor.index.where` selects by mask, and algorithms that used to need loops — relu, counting, zeroing — no longer do.

The subscript write `a[indices] = values` writes once by position list on rank-1 numeric arrays, and a mask produced by a comparison is interpreted as a position list too, so `a[a > 0] = 0` zeroes the entries at positions 0 and 1 rather than every positive element. Rewriting under a condition needs `where`, for example `a = tensor.index.where(a > 0, 0, a)`; position lists only suit the cases where the code genuinely holds an index list. The same program prints byte-identical output under both the `cpu` and `cuda` back ends:

```
import io;
import tensor;
import tensor.kernel;
import tensor.index;

int main() {
    int[] a = [-2, 3, -1, 4];
    io.print(a > 0);
    io.print(tensor.kernel.sum(a > 0));
    double[] f = [-1.0, 2.0, 0.5];
    io.print(tensor.index.where(f > 0, f, 0.0));
    a[a > 0] = 0;
    io.print(a);
    return 0;
}
```

```
[0, 1, 0, 1]
2
[0, 2, 0.5]
[0, 0, -1, 4]
```

The same version also changed one semantic: `==`/`!=` on numeric arrays used to be identity comparison (true when two names refer to the same array) and now compare element-wise. Arrays of non-numeric element kinds still compare by identity, and `a == null` is still a null check.

**Scatter-add (0.14.7).** `tensor.index.scatterAdd` and its in-place form `scatterAddInto` accumulate values into a target array by index; values at repeated indices are summed. Summing several contributions to the same position during gradient backprop is the typical use. The device path accumulates with atomic operations, the host path serially; integer results agree across both paths, while floating-point accumulation depends on summation order, so cross-backend comparison needs a tolerance. Out-of-range indices throw an exception that names the reason; nothing wraps.

```
int[] grad = [0, 0, 0, 0];
tensor.index.scatterAddInto(grad, [0, 0, 2], [5, 7, 1]);
io.print(grad);   // [12, 0, 1, 0]: index 0 receives 5+7
```

**Sorting, dedup, and selection (0.14.6, 0.14.7, 0.14.21).** `tensor.index.sort` and `argsort` sort along a given axis, with each line along that axis sorted independently; the sort is stable and ascending, and NaN lands at the end of a floating-point line. `argsort` returns the permutation order of each line: on a rank-1 array you hand it to `gather` as indices and get the sorted array; on higher-rank arrays you hand the permutation, the original array, and the axis to `tensor.index.takeAlongAxis` (computing `out[line, k] = a[line, indices[line, k]]` per line, the counterpart of NumPy's `take_along_axis`), with the same result.

`unique` and `uniqueCounts` return the sorted, deduplicated values of the flattened array, along with counts in one-to-one correspondence with the values. Subscript reads also accept a rank-1 `int[]` index list: on a rank-1 numeric array `a[indices]` produces a new copy with `out[i] = a[indices[i]]`, sharing the same position-list machinery as the write form `a[indices] = values`. Because the result is a copy, a write like `a[indices][0] = v` does not affect the original array — consistent with NumPy's advanced indexing.

```
int[] a = [3, 1, 2, 1];
io.print(tensor.index.sort(a, 0));
io.print(tensor.index.argsort(a, 0));
io.print(tensor.index.unique(a));
io.print(tensor.index.uniqueCounts(a));

int[] b = [50, 30, 40];
io.print(b[[2, 0]]);
```

```
[1, 1, 2, 3]
[1, 3, 2, 0]
[1, 2, 3]
[2, 1, 1]
[40, 50]
```

**Slice writes (0.14.8, 0.14.17, 0.14.19).** Subscript assignment accepts slice fragments: `m[0:2, 1:3] = blk` writes straight into the base array through the slice view, whose shape, strides, and writability are all decided by the read path's normalization, validation, and residency. A view that lands on a broadcast axis is read-only, and assigning to it throws; a broadcast axis is a dimension of length 1 that gets stretched to the other side's length during an operation, with the pairing rules below.

Compound assignment works directly on views — `m[1, :] += row` — with the base and the subscript fragments each evaluated once. Integer scalar subscripts fold into the view, so `m[:, 1] = v` replaces a whole column. Assignment right-hand sides are relaxed to broadcast-compatible: every dimension either matches or one side is 1, paired right-aligned, the same as the operator broadcast rules.

```
int[,] m = [[1, 2, 3], [4, 5, 6], [7, 8, 9]];
int[,] blk = [[10, 11], [12, 13]];
m[0:2, 1:3] = blk;
io.print(m);
m[1, :] += [100, 100, 100];
io.print(m[1, :]);
io.print(m[-1, 0:2]);
```

```
[[1, 10, 11], [4, 12, 13], [7, 8, 9]]
[104, 112, 113]
[7, 8]
```

**Batched matrix multiply (0.14.23).** For matrix multiply operands of rank 3 and above, the matrices live in the last two dimensions and the preceding dimensions form batch dimensions; the two sides' batch dimensions pair by right-aligned broadcast, so a single rank-2 weight multiplies a whole batch of inputs. Batch dimension lengths are either equal or one of them is 1. A rank-1 operand throws an exception naming the reason and suggesting `dot` instead.

```
int[,] w = [[1, 2], [3, 4]];
int[,,] batch = [[[1, 2], [3, 4]], [[5, 6], [7, 8]]];
int[,,] q = tensor.kernel.matmul(batch, w);
io.print(q[0, 0, 0] + " " + q[1, 0, 0]);   // 7 23
```

**Negative subscripts (0.14.22).** Every subscript position in the language accepts negative values: `a[-1]` is the last element, `s[-1]` the last byte, `m[-1, 0:2]` the last row; the legal range is `-len` through `len-1`, and out of range throws a catchable `IndexOutOfBoundsException`. Where a subscript targets a unit of data rather than a position in an array, negatives do not apply: the unit indices of gather/scatter/takeAlongAxis, `List.removeAt`, `charAt`, `substring`, and the `axis` parameter of tensor functions keep the strict range.

**Two division fixes and the intermediate-type fix.** 0.14.1 corrected two errors in scalar reverse division. `2 / a` hitting a zero unit used to end the process on both back ends: on the host a hardware division trap, on the device an out-of-range write. Now it throws `DivByZeroException` per unit. `0 / a` used to test whether the scalar was zero and throw; in `0 / a` the scalar is the dividend and the real divisors are the array units, so it now throws only when some unit is zero.

```
int[] b = [3, 2];
io.print(0 / b);                  // [0, 0]: legal
int[] a = [0, 2];
try {
    io.print(2 / a);
} catch (Exception e) {
    io.print("caught: " + e.message);
}
```

```
[0, 0]
caught: tensor.div: integer division by zero
```

0.14.2 also fixed the intermediate type: when integer scalars (a `long`, say) enter scalar comparisons, `where`, or scatter kernels, they used to travel through the double carrier — the intermediate type for handing a scalar to a kernel — and values above 2^53 were silently rewritten, 9007199254740993 becoming 9007199254740992; the carrier is now an exact int64, verified end-to-end on both back ends.

**Runtime-produced array shapes need no declaration (0.14.24).** The virtual machine pre-registers array types when loading a program: the 12 io-streamable scalar element kinds plus `string`, one set per rank. A program that never writes out a tensor result of a given rank (a rank-3 comparison mask, a rank-5 broadcast view) no longer aborts on a type-creation failure, and an array written by an io stream can be read back by a program that never declared the writer's shape. Arrays with `struct` or `class` elements still require the reader to declare the element kind.

## 3. Streams, randomness, and determinism

In concurrent programs, randomness is the easiest link to break reproducibility. curand carves windows out of one global sequence using offsets; JAX uses explicit PRNG keys; the shared idea is to decouple which slice of random numbers you take from when it executes. NLang settles the window at enqueue time.

**Stream primitives (0.14.9).** The interface is four actions and one handshake: `tensor.device.streamCreate()` creates a stream, destroyed by `streamDestroy` when it is done with; `streamPush`/`streamPop` bracket a region of code whose enqueued operations all land in that stream, with nesting exactly like braces, the outermost level being the default main stream, and a surplus `streamPop` throwing; `streamJoin` arranges the handoff — the main stream's later operations see everything that stream wrote.

**Private random windows.** Inside a concurrent region (bracketed by `streamPush`/`streamPop`), several streams draw random numbers, and under interleaved execution there is no determined order for which stream takes which window — a common source of non-reproducibility in concurrent programs. The implementation fixes the window at enqueue time: each `tensor.uniform` inside a concurrent region gets a private, non-overlapping window of the global sequence, its position determined by enqueue order and independent of execution order, so concurrent regions never consume each other's random numbers.

`tensor.seed(s)` resets the global random-number engine. Unseeded, every run starts from an arbitrary seed; once seeded, the whole extraction sequence — the main stream's draws and every stream's private windows included — replays in the same order on every run. On the `cpu` and `mirror` back ends all stream calls are no-ops: the same program text with the same batch of draws yields the same result, and only the wall-clock time differs, so reproducibility does not depend on whether a GPU exists.

`examples/mc_streams`, delivered with the installer, runs four-way Monte Carlo pi estimation with the seed fixed by `tensor.seed(7)`. Two consecutive runs on this machine and a third with the `cpu` back end: all three outputs are byte-identical:

```
pi estimate: 3.140557  (inside 3140557 of 4000000)
```

**Cross-device (0.14.11–0.14.13, 0.14.18).** `tensor.device.deviceCount()` queries the number of devices, and `tensor.device.toDevice(a, device)` sends the copy to a specific device: host operands go out as uploads, device operands as cross-device copies — a direct copy when the hardware supports point-to-point, otherwise staged through pinned memory (host memory the operating system will not page out). Computation follows the operands: whichever device they reside on is where the kernel runs.

`examples/mnist_ddp` splits each mini-batch across the devices within every training step, all-reduces the sharded gradients by mean (each device sums and the sum goes back to every device), and then applies the SGD update for that step; with fewer than two devices available the example reports why and exits with code 90, its own exit code. 0.14.18 changed cross-device staging to a ring of 8 pinned slots: slots are lent round-robin and return to the ring when done, and the next user takes a free slot; a reclaimed group of slots waits until the tail of its stream before actually releasing, so concurrent transfers no longer fight over one slot.

## 4. Linux: from compiler to IDE

Porting a server-side program to Linux, three pieces of knowledge keep recurring: the POSIX process exit status carries only 8 bits, SIGPIPE kills the process by default, and TIME_WAIT holds onto a port. This port exposed each of the three in turn, and the handling is now baked into the implementation.

**Toolchain (0.14.10).** 0.14.10 ported the core toolchain to Linux: compiler, virtual machine, debugger, ncc/nvm/ndb, the standard library, and the tensor package with its CPU back end and CUDA plugin; the build uses GCC and a single-configuration CMake, with flex/bison unchanged. Acceptance ran on a machine with two RTX 4090s, covering the unit-test suites, the full end-to-end suite, a CUDA-backend tensor end-to-end subset, and single-GPU mnist training.

The same version settled two network semantics: `SocketException.AddrInUse` and `SocketException.HostNotFound` carry the operating-system error number of the running platform, so one `errorCode` comparison holds on every operating system; SIGPIPE is set to ignore, and writing to an already-disconnected peer reports a catchable EPIPE error through `SocketException` without the process dying.

**IDE (0.14.14).** 0.14.14 ported the IDE to Linux: the solution tree, the editor, build and run, an embedded terminal via libvterm, and an embedded help browser via Qt WebEngine. The release artifact is a self-contained portable archive, and the widget tests run headless through Qt's offscreen platform plugin.

**Findings from acceptance (0.14.16).** 0.14.16 collected fixes for problems found during Linux acceptance, and two semantics were settled there: streaming sockets bind with `SO_REUSEADDR`, so TIME_WAIT left by a forcibly-closed keep-alive connection no longer stops a service from restarting immediately, while UDP keeps its strict duplicate-bind contract; and since the POSIX process exit status carries only 8 bits, e2e_runner compares exit codes at the width the operating system exposes, while Windows keeps the full width.

## 5. The language: additions and tightenings

**Enums are their own type (0.14.26).** Enum values used to participate in arithmetic like integers; now arithmetic, shifts, and bitwise operations all reject enum operands. C++ separates `enum class` from the C-style `enum` for the same reason: an enum's type and its underlying representation are two different concepts. Ordering and equality comparisons still go by the underlying integer, string concatenation still shows member names, and `this` inside an enum method body is still the underlying integer. To get the underlying integer, `as` to `int` first.

```

import io;

enum Color {
    Red = 1,
    Green = 2
}

int main() {
    io.print(Color.Red + Color.Green);
    return 0;
}
```

```
enum.n(line 10, char 14): Error: operator '+' is not defined for enum values; compare them or cast to their integer value first.
```

**`is` type test and struct rendering (0.14.31).** `expr is T` produces a bool and performs no conversion: value types match only themselves; reference objects match their own class, an ancestor class, or an interface they implement; arrays match element kind and rank; `null` matches nothing.

Structs can participate in conversion to `string`, rendering as `Name{field=value, ...}` in `io.print`, string addition, `string` parameters, interpolation, `toString()`, and as elements of containers or arrays: fields appear in declaration order, strings are quoted, enums show member names, and nested structs expand recursively. Structs remain plain data; methods still live in classes.

```
struct Point {
    public int x;
    public int y;
}

Point p = Point{1, 2};
io.print("p = " + p);
io.print(p == Point{1, 2});

class Base {
}
class Sub : Base {
}
Base b = Sub();
io.print(b is Sub);
io.print("hi" is int);
```

```
p = Point{x=1, y=2}
true
true
false
```

**Reference comparison reads through `&`.** Reference comparison reads the value behind `&`: two references are equal when the values they point to are equal, even if there are two separate storages behind them. Classes, arrays, and function handles still compare by identity. This changes the behavior of existing code; logic that judged equality by reference identity needs rewriting.

**Interpolation accepts expressions (0.14.28, 0.14.30).** Inside `${...}` the accepted content widened from bare identifiers to common expressions: member access, calls, arithmetic and comparison, generic calls; type arguments parse as ordinary expressions too; named arguments, `out` arguments, and initializer lists remain unsupported. The lexer tracks brace depth and string boundaries inside `${...}`, so strings work normally within interpolation — the double quotes in `${ f("ab") }`, character literals, comments, and nested interpolations all parse as ordinary expressions. `$$` remains the escape for a literal dollar sign, and `$${name}` yields exactly the text `${name}`.

```
string shout(string s) {
    return s + "!";
}

int a = 1;
io.print("${ shout("ab") }");
io.print("${a + 2}");
io.print("$${a}");
io.print("${ "outer ${a}" }");
```

```
ab!
3
${a}
outer 1
```

**Direct initialization is retired (0.14.29).** The C++-style spelling `T name(args);` is no longer a declaration. It created ambiguity between function call and object declaration and interfered with parsing the first argument in top-level declarations; statements like `Point p(1, 2);` are rejected from now on. Rewrite uniformly as `T name = T(args);` — the same shape as C#, Java, Kotlin, and Swift — and the construction expression itself is unchanged.

```
direct.n(line 10, char 10): Error: direct initialization is retired; write 'T name = T(args);'.
```

**Subscripting a non-subscriptable type is rejected (0.14.27).** For a spelling like `x[0]` whose base is a scalar, struct, class, or enum value, what used to compile and fail at runtime on an empty array handle is now rejected at compile time, naming the actual kind — `x[0]` on an `int`, for example. Assignment and compound assignment follow the same rule.

```
sub.n(line 6, char 14): Error: subscript requires an array, string, List or Dict base, got "Int32".
```

**Virtual dispatch keys on signature; overriding requires `override` (0.14.32).** The key of virtual dispatch moved from "method name" to "name + parameter types (including `&`/`const` qualifiers) + the method's own type-parameter count": subclasses may declare same-named overloads beside an inherited virtual method, and interface implementations pair by signature. Accordingly, every override (implementing an interface method included) must say `override`: a missing `override` is a compile-time error, and an `override` with nothing to override is an error too — `override` becomes a reserved word. C++11's `override` and C#'s split between `new` and `override` address the same class of problem: make the intent to override a checkable declaration instead of relying on signatures happening to match. The three protocol methods `toString`, `equals`, and `getHashCode` each have a fixed signature; same-named overloads cannot change how they dispatch.

```

import io;

class Shape {
    public virtual int sides() {
        return 0;
    }
}

class Tri : Shape {
    public int sides() {
        return 3;
    }
}

int main() {
    return 0;
}
```

```
ovr.n(line 11, char 12): Error: The method "sides(): Int32" overrides "Shape.sides(): Int32"; add the 'override' modifier.
	ovr.n(line 5, char 12): See also the declaration of "Shape.sides(): Int32".
```

## 6. Libraries

0.14.15 added two packages. `web` is a web framework that depends on no external components: the `App` facade, a route table with a middleware chain, sessions and session storage, static files, server-sent events, multipart forms, plus two examples that end by themselves (one initiates a request on purpose, one exits when the run finishes); the HTTP stack still contains no native code of its own, keeping the 0.13-line implementation.

`json` provides `json.parse` and a complete DOM: the `JsonValue` tree, node classes distinguished by `kind`, and `JsonException` naming the position and the reason of every parse failure.

The same version also brought imports of compiled artifacts: an import statement can resolve a compiled `.npkg` archive directly (native library members included), and the two resolution rules are recorded in the manual — a source archive outranks a compiled one, and with several archive directories configured the first listed one wins. New in the same release: `fs.writeBytes`, `fs.modifiedTimeMs`, and `math.randomBytes` (from the operating system's cryptographically secure source).

## Upgrade notes

1. `==`/`!=` on numeric arrays are now element-wise comparison, not identity; arrays of non-numeric element kinds still compare by identity, and `a == null` is still a null check. Code that relied on identity semantics moves to element-wise comparison or an explicit null check.

2. Reference comparison reads through `&`: equal pointed-to values mean equal references; classes, arrays, and function handles still compare by identity. Code that relied on reference identity for equality needs rewriting.

3. `override` and `is` are reserved words. Overriding a virtual or abstract method, or implementing an interface method, requires `override`; `toString`, `equals`, and `getHashCode` dispatch by their own fixed signatures, and same-named overloads cannot change that.

4. `T name(args);` is retired in favor of `T name = T(args);`; structs without constructors initialize with the `Point{1, 2}` initializer list.

5. Enums no longer take part in arithmetic, shifts, or bitwise operations; to get the underlying integer, `as` to `int` first.

6. Negative subscripts work within `-len` through `len-1`; the unit indices of gather/scatter/takeAlongAxis, `List.removeAt`, `charAt`, `substring`, and the `axis` parameter of tensor functions do not wrap.

7. Subscripting a scalar, struct, class, or enum value moved from a runtime failure to a compile-time rejection.

8. `0 / a` throws only when some array unit is zero; big integers that traveled through the double carrier (above 2^53) now take an exact int64, and results previously rewritten are restored to exactness.

9. Native modules must be rebuilt: the host ABI rises to 17 (the device-selector hook), and the artifact format stays NCU 2.36. Building the CUDA plugin needs the CUDA 12.6 toolchain and a compatible driver; the host runtime itself does not depend on a GPU.

10. The tensor package split into dotted submodules starting 0.14.25, and function names must be qualified by their dotted submodule: `tensor.kernel.sum`, `tensor.index.where`, `tensor.device.backend()`; the moved function families have no old unqualified spellings left, and the package's root module keeps entries like `tensor.seed`, `tensor.uniform`, and `tensor.relu`.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

The above corresponds to NLang 0.15.0; earlier versions are on the releases page.
