---
slug: concurrency-impl-7-native-calls
title: "Implementing a Concurrent Language (Part 7): Concurrency and Native Calls"
date: 2026-11-05
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170124784
  date: 2026-11-05
translated: 2026-12-24
---

You may have met this situation: a service running perfectly picks up a few hundred bytes of local code that reads a configuration file, and garbage-collection pauses jump from tens of milliseconds to seconds. The new code does no heavy computation and shows no obvious leak, yet it occasionally stalls the whole runtime and drags down API response times. Swap the file-reading function for a pure computation function and the problem vanishes instantly.

Both functions are implemented in C++ and use the same native-call interface. The only difference: **one only computes, the other can block on disk I/O.**

Problems like this are not exclusive to scripting languages. Go's cgo, JNI calls inside Java virtual threads, and CPython's C extensions all have to manage the scheduling boundary between a runtime and native code.

The root cause: once control flow enters local code, the language runtime can usually neither observe what happens inside it nor manage the native call stack the way it manages bytecode. If a native function blocks, the runtime may lose an execution carrier; and if garbage collection still has to wait for that carrier to reach a safe state, a localized block can escalate into a system-wide stall.

This is an easily overlooked question in concurrent language design: **how do scheduling, lock management, and garbage collection keep working normally when the execution of local code is beyond our control?**

## 1. Why Native Calls Pin Virtual Threads

### 1. From a schedulable virtual stack to an uncontrollable native stack

[Part 1](https://blog.csdn.net/DLite/article/details/169451720) introduced the M:N scheduling model and the parking mechanism of virtual threads.

During ordinary bytecode execution the runtime knows a virtual thread's call stack, execution position, and state, so it can suspend execution at agreed safe points and resume once conditions allow. A virtual thread never permanently owns an OS thread: when a manageable wait occurs, its execution context parks and the underlying carrier goes on to run other tasks.

Native calls break this premise. Once control flow enters a C++ function, execution leaves the bytecode interpreter. The runtime can no longer suspend, save, and restore the native call stack by the rules it uses for bytecode frames, nor can it tell on its own when the function might block. An execution process the runtime used to schedule becomes one that must wait for an external function to return. The change hits three things at once.

### 2. Scheduling: the carrier can be tied up for a long time

While running bytecode, a virtual thread can yield voluntarily or park when waiting. Inside a native function, control belongs to native code. If that function performs a blocking file read, the underlying OS thread may enter a wait state outright. The virtual thread cannot proceed, and the carrier it occupies cannot run any other virtual thread either. On a single-carrier runtime that may mean all bytecode execution halts; on a multi-carrier runtime, it means one fewer schedulable carrier.

### 3. Locks: uncontrollable wait regions cannot be straddled

[Part 2](https://blog.csdn.net/DLite/article/details/169552814) described NLang's storage-domain lock mechanism: the runtime partitions internal storage into domains, each guarded by its domain lock, with other synchronization mechanisms covering the parts that cannot be split by domain.

Native calls must reckon with lock ownership. Entering a function that may block for a long time while holding a runtime lock blocks every other carrier that needs that lock too. Releasing the lock before the call instead requires guaranteeing that the native function does not depend on the former exclusivity and that the execution context is correctly restored on return. Hence: **the blocking property of a native call must be part of the lock-management protocol — it cannot simply be treated as an ordinary function call.**

### 4. GC: stacks it cannot scan, carriers that cannot rendezvous

[Part 6](https://blog.csdn.net/DLite/article/details/169937936) covered the GC root set and object-handle management. The collector can scan execution contexts maintained by the runtime, but it cannot automatically understand object references living in arbitrary C++ stack frames. If a native function holds raw addresses of managed objects, the collector needs an explicit protocol to keep those objects valid.

The second problem is the GC rendezvous. Some collection phases require all participating carriers to arrive at an agreed safe state. If one of them is executing native code the runtime cannot suspend, the collector may end up waiting for it to return. A native call therefore has to solve two problems at once:

- **Object liveness**: managed objects used by local code must not be collected prematurely.
- **Execution safety**: while local code blocks, it must not indefinitely delay GC operations that need everyone to cooperate.

The phenomenon of a carrier being held by unloadable execution frames or constrained execution states is usually called pinning. Pinning is not necessarily a bug in itself, but in an M:N concurrency model long-lived pinning erodes the scheduling advantage of virtual threads.

## 2. How Other Runtimes Handle Native Blocking

Ordinary network I/O can usually be wrapped by the runtime: Go drives many connections through its netpoller; Erlang isolates external programs from VM schedulers with ports. Third-party C/C++ functions are different: no runtime can universally decide whether a compiled piece of native code will block, nor reliably predict its execution time — the same function may behave differently with different inputs or environments. Mature runtimes therefore make the blocking risk explicit through specific calling protocols and apply different isolation measures.

### 1. Go: hand the P away to keep scheduling alive

Go's scheduler uses the G/M/P model, whose structures appeared in [Part 5](https://blog.csdn.net/DLite/article/details/169837599):

- G — a goroutine.
- M — an OS thread.
- P — the logical-processor resource needed to run Go code.

When a goroutine enters an ordinary system call, its M may block, but the scheduler hands the P to another M so runnable goroutines keep executing. Go's scheduler coordinates the P handoff at syscall entry, return, and background-monitoring stages, and the background monitor can also prompt a P loose from an M stuck in a long syscall. When the syscall returns, the original M tries to re-acquire a P; if none is immediately available, its goroutine rejoins through the scheduling path.

The design's core is not making blocked native code preemptible but: **even when an OS thread is blocked, stop it from continuing to monopolize Go's logical scheduling resource.** The price is that the runtime may need more OS threads to carry the simultaneously blocked calls. And calls into external code such as cgo must obey the Go/C rules for pointer passing, calls, and thread management.

### 2. Erlang: isolate slow functions with dirty schedulers

Erlang's NIFs (Native Implemented Functions) allow local functions written in C. An ordinary NIF runs directly on an Erlang scheduler thread and should return quickly; if an NIF ties up a scheduler thread for long, that scheduler cannot serve other Erlang processes. For divisible work, mechanisms like `enif_consume_timeslice` cooperate with the scheduler to avoid long monopolization. For long computations or blocking operations that cannot be split, there are dirty NIFs.

Dirty NIFs run on dedicated dirty schedulers, keeping ordinary schedulers free. The core idea: **quarantine uncontrollable or long-running native operations away from the threads that drive normal concurrency.** The scheme needs extra scheduling resources, and a dirty scheduler can still block.

### 3. Java: pinning narrowed, but JNI remains constrained

Java virtual threads separate an unloadable execution stack from the underlying carrier thread so many virtual threads can share few platform threads. JEP 491 improved how virtual threads cooperate with `synchronized`, reducing monitor-induced pinning. JNI, however, keeps special restrictions.

While a virtual thread is executing a native method, or its stack contains native frames that cannot be safely unloaded, the runtime may not move that execution state off the carrier thread — native code may depend on native stack addresses, calling conventions, and other state the runtime cannot manage directly. For long-blocking native calls a practical engineering answer is a dedicated pool of platform threads to carry the operation, handing the result back through a Future-style async interface. That does not remove the underlying block; it keeps a long block off the critical virtual-thread execution path.

### 4. CPython: release the GIL explicitly

In the classic GIL-based CPython, executing Python bytecode requires holding the Global Interpreter Lock. A C extension that blocks while holding the GIL starves every other Python thread that needs the GIL. So CPython provides an explicit release-and-reacquire pair:

```
Py_BEGIN_ALLOW_THREADS
// blocking work that does not touch Python objects
Py_END_ALLOW_THREADS
```

The macro pair lets a C extension release the GIL across a blocking section and retake it before returning. The constraint is equally explicit: after releasing the GIL you must not touch Python objects without the proper thread state and synchronization. Note that CPython's threading and GIL behavior varies by version and build mode; this section discusses the classic GIL mode's C-extension calling protocol.

### 5. What the four schemes share

| Runtime | Main risk | Mechanism | Cost or limit |
| --- | --- | --- | --- |
| Go | Syscalls tie up an M | scheduler hands the P to another M so Gs keep running | more OS threads |
| Erlang | slow NIF hogs a normal scheduler | dirty NIFs on dirty schedulers | extra execution resources |
| Java | JNI and other native frames pin the carrier | constrain native calls, dedicated thread pools when needed | those native frames cannot be unloaded |
| CPython | C extensions holding the GIL too long | release the GIL around blocking sections | Python-object access rules while released |

The implementations differ but the idea is the same: **when the runtime cannot directly manage waits inside native code, it must identify the risk at the call boundary and decide which resource pays for the block.** The difference lies in who carries that responsibility — the scheduler, the calling protocol, or the author of the native function.

## 3. NLang: Writing the Blocking Property into the Native-Call Protocol

NLang handles native functions by explicit declaration. Native modules enter the runtime through a C ABI; the language side only declares signatures, while the implementation and calling behavior are decided by the interface the host registers.

### 1. Check the ABI before the module loads

The first risk of a native module is not necessarily concurrency — it may be ABI incompatibility. If a module uses a different parameter layout, callback table, or object-encoding scheme than the current runtime, even when the calls "work", memory corruption may still follow. NLang therefore requires each native module to export two C symbols:

- `nlang_abi_version`: reports the ABI version.
- `nlang_native_init`: performs the native-function registration.

The loader resolves the ABI version probe first and only calls the module's init function after confirming compatibility. The order matters: if init ran before the version check, an incompatible module might already have registered wrong function pointers into the host table, and those pointers could dangle even after the module is unloaded.

A macro generates the version probe automatically, so module authors mostly just register functions:

```
NLANG_DEFINE_NATIVE_INIT {
    reg(registry, "math", "natAdd", &natAddImpl);
    regBlocking(registry, "fs", "readFile", &fsReadFile);
}
```

There are two registration flavors:

- `reg`: for functions honoring a non-blocking calling contract.
- `regBlocking`: for functions that may block.

The language side does not care which:

```
native int natAdd(int a, int b);
native string readFile(string path);
```

Identical native function declarations may follow different runtime execution policies. **The blocking property is decided by the registration flavor, not inferred from the script-level signature.** This keeps low-level scheduling details away from the scripting language, but it obliges native-module authors to choose the registration correctly.

### 2. Non-blocking functions: `reg`

`reg` serves short local operations that are known not to block externally — simple numeric computation, for example. On this path the runtime does not hold an internal lock across the whole native call; instead, host callbacks mediate access to managed resources. The native function must respect two basic constraints:

1. Perform no operation that may wait a long time on resources outside the VM.
2. Touch VM-managed containers, strings, streams, and the like only through host callbacks.

Host callbacks acquire and release whatever locks they need, keeping the native function from holding a runtime lock across callback boundaries. A simple integer addition needs no external resources and fits `reg` naturally; reading files, waiting on network responses, or taking an external lock that may be contended for a long time do not meet this path's non-blocking requirement. Note that `reg` is not an automatic proof of execution time — it is a contract the native module makes to the runtime.

### 3. Blocking functions: `regBlocking`

For local operations that may wait on external resources, NLang uses `regBlocking`. The key move on this path is separating the native block from the virtual thread's execution context. Before the call the runtime performs the necessary state handoff: releasing the relevant locks, saving the call data, registering GC roots, and converting the virtual-thread context into a safely waiting state. While the native function runs, other carriers keep using runtime resources, and the collector no longer treats the detached context as a carrier still executing bytecode. When the native function returns, the runtime hands the result back to the context and resumes execution per the scheduling protocol.

Because the locks were released, the blocking section may never assume exclusive access to VM storage: even callback access to host objects must follow the normal synchronization rules. The difference between the two registrations is thus not a flag — it is two different runtime-collaboration protocols.

| Aspect | `reg` | `regBlocking` |
| --- | --- | --- |
| Fit | short, non-blocking computation | possible external blocking |
| Blocking declared | long blocks disallowed | blocking explicitly allowed |
| Virtual-thread context | managed via the ordinary native-call path | safe handoff before the call |
| Call data | constrained call-frame data | copied into independent storage |
| GC cooperation | relies on prompt return and the calling protocol | maintains its own roots and safe state |
| Resource cost | relatively low | data handoff plus a carrier in use |

For functions whose blocking behavior is unknown, prefer `regBlocking` — do not let an unverified wait into the non-blocking path.

## 4. Value Cells and Call Frames: Crossing the Language Boundary

Beyond scheduling, native calls must answer a basic question: how do script values reach a C++ function? NLang standardizes every native function into one calling signature:

```
void fn(
    NativeHost* host,
    uint8_t* ret,
    const uint8_t* args,
    int argc
);
```

where:

- `host`: the host callback table.
- `ret`: where the return value goes.
- `args`: the array of argument value cells.
- `argc`: the number of argument cells.

### 1. One uniform 8-byte value cell

Arguments and results travel in fixed 8-byte value cells. Each type encodes into a cell as follows:

| Type | Cell layout |
| --- | --- |
| `int`, `short`, `byte`, `bool`, `char` and unsigned forms | low 4 bytes |
| `float` | low 4 bytes hold the IEEE 754 single-precision bit pattern |
| `long`, `double` | the full 8 bytes |
| strings, objects, arrays, containers, function values — any reference | low 4 bytes hold a 32-bit heap handle |

For 4-byte types the remaining bytes take no part in interpreting the value. The fixed layout simplifies the calling convention: the native function never computes per-argument storage spans, and the access rule stays uniform — **one cell per argument, always 8 bytes apart.**

### 2. A complete native addition function

Take `natAdd`:

```
void natAddImpl(
    NativeHost* host,
    uint8_t* ret,
    const uint8_t* args,
    int argc
) {
    int a, b;
    // the first argument sits in cell 0
    memcpy(&a, args, sizeof(a));
    // the second argument sits in cell 1
    memcpy(&b, args + 8, sizeof(b));
    int sum = a + b;
    // write the result into the return cell
    memcpy(ret, &sum, sizeof(sum));
}
```

`memcpy` is used rather than casting the byte pointer to `int*`, to dodge needless alignment and type-aliasing assumptions. The call-frame rules are basic:

- the argument area is read-only;
- the return area is write-only;
- the native function must not access outside the call frame;
- reference types are accessed through handles, never decoded as object addresses.

These rules wall off the language's internal value representation from the C++ implementation.

### 3. Why blocking calls must copy their arguments

`regBlocking` raises one more question: the native function may keep touching the arguments and the return slot while the virtual thread is parked. Handing it `args` and `ret` from the live call frame means both still reference frame storage managed by the scheduler — and once that frame migrates, gets reused, or has its state adjusted, addresses go stale or data races appear.

NLang therefore copies the argument cells and result cell into independent storage before entering the blocking section, registering GC roots as needed. The native function works on a private copy, never the virtual thread's live call frame; on return the result is copied back into the value cells and the runtime resumes execution. The handoff costs one extra copy but draws a clear ownership line: **the virtual thread's call frame belongs to the scheduler; local call data during the block lives in independent storage.**

### 4. A minimal call example

NLang's test host ships ready-to-call native test functions:

```
import io;
native int natAdd(int a, int b);
int main() {
    int r = natAdd(20, 22);
    io.print("natAdd(20, 22) = ${r}");
    return 0;
}
```

Output:

```
natAdd(20, 22) = 42
```

In the corresponding test environment the file must be named `native_args.n`, because the test host derives the package name from the file name. Rename the file and the native module lookup fails, listing the directories searched. That is the test host's package-name convention, not a requirement of the native-call ABI itself.

## 5. Handles and Raw Pointers: Safety Versus Access Efficiency

Passing scalars is only half of a native call; strings, arrays, and objects are managed data. The question: give native code real memory addresses, or an indirect identifier? The choice directly shapes garbage collection, memory layout, and access efficiency.

### 1. Why most managed runtimes use handles

For any collector that moves objects, exposing an object address to local code is dangerous: suppose a native function saves an array's address and the collector relocates the array mid-call — the saved address goes stale. Many runtimes therefore use opaque references or handles across the language boundary:

- JNI uses spec-regulated object references.
- V8 offers handle types such as `Local<Value>`.
- NLang represents managed references as 32-bit heap handles.

A handle is not the object's true address: the native function reaches the object through runtime-provided interfaces, which let the runtime uniformly check reference validity, object type, and access rules. The indirection has a price: for a hot large array, fetching every element through a callback can push call and lookup overhead up substantially.

### 2. Pinned views: a direct path for hot array access

To cut per-element callback cost, NLang offers the `getArrayView` pinned view. A native function that takes an array view gets:

- the number of dimensions;
- the length of each dimension;
- the stride of each dimension;
- the element type;
- the byte size of each element;
- a pointer to the array data.

Arrays are row-major — the last dimension varies fastest. A stride says how many elements to cross when moving one position along a dimension; combine it with the element size and you get byte offsets. For matrix-style work that streams through many contiguous elements, this avoids one host callback per element.

NLang's collector never moves allocated objects, so an array's data address never changes under compaction while the object is alive — the foundation for direct data access. Still, **a never-moving object address does not license keeping a raw pointer indefinitely.** The array can still be freed, and access rights and lifetime remain governed by the calling protocol. A pinned view is therefore valid only for the duration of one native call; it must not be cached for later calls.

### 3. Why a pinned view cannot be copied

One easy-to-miss detail of NLang array views: the view struct must not be copied directly. The stride pointer refers to storage inside the view struct itself. Copy the struct and the copy's stride pointer may still point into the original view's internals rather than its own storage; when the original view expires, the copy holds a dangling pointer.

Early implementations kept some view information in a shared scratch buffer: creating several views back to back could let the later one clobber data the earlier one depended on. The fixed implementation gives every view its own internal storage, so views no longer overwrite each other — but the no-copy restriction remains in the interface: when you need multiple views, call the acquisition interface again instead of duplicating an existing view struct.

### 4. String callbacks expire even sooner

Some host callbacks return a pointer to string data — interfaces like `getString` — and such pointers are typically guaranteed only until the next related callback. If a native function needs the data longer, copy it immediately into its own memory. Never stash a callback's temporary address in a global, and never assume it survives other callbacks.

### 5. Compared with other runtimes

JNI also offers critical-section access to primitive array data, e.g. `GetPrimitiveArrayCritical`, whose strict hold-time and operation restrictions exist to avoid obstructing JVM GC activity. CPython strikes a different balance: in the classic object model `PyObject*` is the real object pointer — objects generally do not move under GC — but the usual rules of reference lifetime and thread synchronization still apply.

NLang's design lands near: **ordinary objects through handles, hot array work through direct views with a restricted lifetime.** Handles provide the safety boundary; pinned views cut the cost of bulk data access.

## 6. Contract Violations: Why a Blocking Mistake May Throw No Exception

Declaring blocking explicitly simplifies the runtime's implementation, but invites one question: what happens if a native module registers a long-blocking function with `reg`? The answer is usually not a tidy exception.

### 1. The block happens where the runtime cannot see

Picture a native function that once only computed, later edited to also read a file — while its registration stays:

```
reg(registry, "fs", "readFile", &fsReadFile);
```

Once the function enters blocking I/O, the runtime may no longer observe this execution context through its normal bytecode scheduling flow. On a single-carrier configuration, other virtual threads simply stop making progress; on a multi-carrier configuration, only one carrier is held — the others keep running, but safe points or GC rendezvous that need the stuck carrier get delayed.

Such problems have a further twist: the usual virtual-thread deadlock detection may not find them. The wait detection described in [Part 5](https://blog.csdn.net/DLite/article/details/169837599) depends on wait relationships the runtime can see; a thread blocked in a native call the runtime never registered is not a normal virtual-thread wait state. The logs stay clean — only thread stacks or native debug information reveal where it is stuck.

### 2. Why the runtime cannot just auto-detect

Whether a native function blocks is not decidable from its signature alone. The same function may:

- return instantly on a cache hit;
- touch the disk on a miss;
- wait on an external lock for specific inputs;
- stall for a long time under resource pressure.

Even timeout monitoring only notices that a call has run long — in general it cannot safely force-terminate C++ code mid-run. NLang therefore relies on contract, not automatic inference, for native blocking behavior, while checking mechanically whatever can be checked early:

- verify the ABI version at module load;
- confirm the registration before the call;
- restrict access to managed objects through host interfaces.

Whether a native function honors its non-blocking promise still rests on developer review and tests.

### 3. Blocking isolation is not unlimited concurrency

`regBlocking` keeps native waits from directly delaying certain runtime operations, but a blocked call still occupies a thread: a carrier executing a blocking native call may still be held by the underlying OS call, so the number of concurrent blocking native calls is bounded by the available carriers — calls beyond that capacity queue up, in the current NLang implementation. On the default single-carrier configuration, exactly one blocking native call runs at a time.

Two concepts to keep apart:

- **Scheduling and GC isolation**: the blocked context has completed its safe handoff, its locks are released, and the collector need not wait for it to return to bytecode.
- **Execution resource occupancy**: the underlying carrier is still consumed by the native call and cannot carry other native-bound work meanwhile.

The first solves the runtime's safety and coordination problem; the second still shapes throughput. Classifying calls correctly bounds the blast radius of a block; it does not erase the wait itself.

## 7. What One GC Pause Says About Interface Design

Back to the configuration-file problem from the top. The native function was registered with plain `reg` while doing blocking disk I/O inside. Whenever the disk operation slowed, the carrier stayed trapped in native code, late to the safe-point coordination the runtime needed — and in collection phases that assemble every carrier, that lateness surfaced as a longer GC pause.

Switching the registration to `regBlocking` lets the runtime complete the context handoff, release the relevant locks, and maintain the necessary GC roots before entering the call. The disk read still waits, but it no longer delays the GC rendezvous the old way. The C++ implementation did not change; the script-level declaration did not change. The only change was the blocking property declared at registration.

The case shows that a native-call interface is more than a conduit for arguments and return values — it is the cooperation boundary between the scheduler, lock management, and the collector.

### Rules for choosing the registration

For NLang native modules a simple rule suffices: **functions that provably finish quickly and never wait on external resources get `reg`; functions that may block, or whose blocking property cannot be confirmed, get `regBlocking`.** The first saves the runtime's data-handoff cost; the second contains uncontrollable waits through explicit isolation. Never register a genuinely blocking function as non-blocking to save one call's overhead: performance tuning only touches a local execution cost, while a wrong blocking classification can distort the scheduling and GC of the entire runtime.

## Closing

Native calls form a special boundary between a managed runtime and native code. Inside bytecode the runtime controls execution position, call stacks, locks, and object lifetimes; inside C/C++ those powers run into native calling conventions and the behavior of foreign code. Go, Erlang, Java, and CPython answer with scheduling-resource handoff, dedicated schedulers, isolated execution threads, and explicit interpreter-lock release respectively — all expressions of one design principle: **since waits inside local code cannot be controlled directly, state the risk at the call boundary and cap how far it can reach into the rest of the runtime.**

NLang implements that principle as three cooperating mechanisms:

1. **ABI version probe**: incompatible code is stopped before it can enter the runtime.
2. **Blocking-property registration**: `reg` and `regBlocking` select distinct scheduling and lock-management protocols.
3. **Controlled data handoff**: value cells, handles, GC roots, and independent call data keep the memory-safety boundary intact between native functions and virtual threads.

Among these, declaring the blocking property correctly matters most. One native call may be a handful of lines of code, yet be enough to reshape the scheduling behavior of the whole runtime. For an M:N concurrent language, native code is not forbidden from blocking — **what is forbidden is surprising the runtime with a block it was not ready for.** Writing that distinction into the interface protocol is what lets native extensibility and a lightweight concurrency model coexist long-term.

---

## References

### Series articles

1. [Part 1](https://blog.csdn.net/DLite/article/details/169451720)
2. [Part 2](https://blog.csdn.net/DLite/article/details/169552814)
3. [Part 3](https://blog.csdn.net/DLite/article/details/169618102)
4. [Part 4](https://blog.csdn.net/DLite/article/details/169735225)
5. [Part 5](https://blog.csdn.net/DLite/article/details/169837599)
6. [Part 6](https://blog.csdn.net/DLite/article/details/169937936)

### Related technical documents

- Go runtime: scheduler and system-call mechanics
- Erlang/OTP: NIFs and the dirty scheduler
- OpenJDK: JEP 491 (Synchronize Virtual Threads without Pinning)
- OpenJDK: JNI Specification
- Python/C API: Thread State and the Global Interpreter Lock

## Appendix: Glossary

| Term | Meaning |
| --- | --- |
| Native function | a function implemented in a host language such as C/C++ and called by the language runtime through an agreed ABI |
| ABI | application binary interface — the rules for function calls, data layout, version compatibility, and so on |
| Value cell | the fixed 8-byte parameter/result storage unit of the NLang ABI |
| Blocking section | a native-call region declared with `regBlocking` where external blocking is allowed |
| Handle | an identifier that indirectly references a managed object; not the object's true address |
| Pinned array view | a view granting direct access to array data for a restricted lifetime |
| Pinning | execution state that keeps holding an underlying carrier because it cannot be safely unloaded |
| Carrier | the underlying OS thread or execution resource that carries virtual-thread execution |
| GC root | the set of starting references from which the collector determines object reachability |

**NLang project:** [https://github.com/dliting/nlang](https://github.com/dliting/nlang)
**Downloads:** [https://github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
