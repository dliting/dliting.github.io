---
slug: concurrency-impl-6-gc-and-multicore
title: "Implementing a Concurrent Language (Part 6): Garbage Collection and Multiple Cores"
date: 2026-11-03
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/169937936
  date: 2026-11-03
translated: 2026-12-24
---

When you write an ordinary single-threaded program, the GC and multithreaded locks are largely transparent to you. In an M:N virtual-thread runtime, stacks can be suspended and stashed in heap memory while several OS threads (carriers) run code in parallel at the same time. Layer the two together, and garbage collection and locking run into a lot of special trouble a single-threaded program never meets.

Move the call stack onto the heap, and suspended frame stacks fall under the garbage collector's (GC's) management; open up multicore parallelism, and lock splitting, safe-point rendezvous, and the like come with it. Combined, an M:N runtime (see [Part 1](https://blog.csdn.net/DLite/article/details/169451720)) faces two core problems: if the collector misses a suspended stack in its scan, objects still in use get collected by mistake; and when several carriers run truly in parallel, how locks should be split so they don't drag each other's performance down. This post covers exactly those two things: how the GC handles suspended execution flows, and how locks shrink stage by stage to fit multicore. Safe points are covered in [Part 1](https://blog.csdn.net/DLite/article/details/169451720), and contexts in [Part 2](https://blog.csdn.net/DLite/article/details/169552814).

**Reading guide**: if you run across an unfamiliar term while reading, the concept appendix at the end of the post has short entries — and if skipping it won't cost you the main line, skip it freely.

### 1. Suspended stacks must be roots

The GC decides whether an object is alive by **reachability analysis**. Picture the GC as walking a graph: start from a batch of origins that "definitely are still alive", follow references all the way out, and keep whatever is reachable. That batch of origins is the **root set** — global variables plus every call stack that is running or suspended. Anything the roots cannot reach is declared unused and eligible for collection.

A suspended frame stack is full of live object references — miss one line during collection and the program ends up touching a collected object. Suspension moves the stack out of execution semantics and into the GC's bookkeeping; that is the debt [Part 1](https://blog.csdn.net/DLite/article/details/169451720)'s "moving the call stack onto the heap" must repay.

Three runtimes, three ways of repaying.

**Loom**: stack chunks are ordinary Java-heap objects to begin with, so the GC scans them naturally — no extra design needed, at the price of per-frame copying on freeze and thaw. The upside is reusing Java's existing GC; the downside is the copy cost on suspend and resume.

**BEAM**: every process gets its own small heap, decoupling collection from the global scale — collecting one process disturbs nobody; the price is that processes cannot share memory, and message passing is the only channel. Excellent isolation, but the cost is that sharing objects is no longer convenient.

**NLang**: suspended frame stacks enter the GC root set as a whole via the scheduler registry, suspension costs zero copies, and the price is that scan precision must be guaranteed by hand. Chasing zero-copy suspension means solving the hard problem of the GC scanning suspended stacks yourself.

NLang's collector is a non-moving, non-generational mark-sweep: objects live in fixed slots, a handle is just a 4-byte slot index, and 0 means null. The mechanism is transparent to the user — nothing needs a manual free after creation, and handles are passed around like ordinary values. Non-moving caps the cost of a conservative misjudgment — treating a word that is not a pointer as a pointer keeps at most one extra dead object alive and can never produce a dangling reference.

Here comes the problem: how does the GC tell whether a number on the stack is an ordinary value or a reference to a heap object? Guess wrong and either a live object gets collected by mistake or memory leaks. NLang solves it with a compile-time bitmap.

The precision scheme has two layers. The first is an exact compile-time bitmap: when a function is emitted, every frame slot gets a 2-bit class tag — plain value, string handle, heap object reference, or a two-domain slot whose class the bitmap cannot pin down exactly; four slots pack into one byte, serialized into the module file along with the compiled output. The bitmap covers the return slot, the evaluation staging area, and the local variable area; formal parameters are not in the bitmap — the declaration table scans them exactly by declared type. When the collector sweeps a frame it checks these 2 bits slot by slot to decide how to scan: value slots are skipped outright; string slots probe the string storage only; heap-reference slots probe the object heap only; two-domain slots probe both domains. The second layer is the probe itself for two-domain slots: a conservative value test — the same 32-bit word is checked against both the string-handle range and the heap-index range, and whichever range it lands in decides which kind of root it is. It is not a fallback of last resort, but the official classification used whenever the bitmap cannot give an exact class.

This classification carries a historical lesson. Early scanning trusted only the declaration table; in a call like `f(g(), h())`, `g()`'s result object lives only in the calling frame's evaluation staging slot while the arguments are being assembled, and an allocation inside `h()` can trigger a collection in the middle — the object gets swept away. Frame-level conservative scanning plugged the hole first, and was promptly superseded by the compile-time bitmap — the fixed staging area has been permanently tagged with the two-domain class ever since, merging the precision layer and the fallback layer into one.

Below is a simplified pseudo-protocol for the GC safe-point rendezvous. It is an internal implementation detail — if it does not parse for now, skip the pseudocode and read the conclusions that follow.

Once carriers run in parallel, collection switches to a stop-the-world rendezvous: carriers walk to safe points and check in one by one, and the last to arrive performs the collection on everyone's behalf. Collection is triggered by allocation pressure and executes at safe points — loop back-edges and function entries, two spots already on the path. Before entering bytecode execution each thread registers an "execution bit" marking itself as executing, and the rendezvous denominator is the count of those execution bits. The protocol holds just three numbers — the request epoch (a global counter incremented by one each collection round; waiters sleep until the current round's collection completes), the denominator snapshot, and the arrival count:

```
Safe point (back-edge / function entry):
    if rendezvous in flight:  deregister the execution bit, arrivals + 1   // the last arriver falls through
    if pressure over threshold:  initiate rendezvous, denominator = threads currently executing, count self as first arrival
    if not all arrived:  sleep until this round's collection completes, re-register the execution bit, return and keep running
    mark:    scan both root classes + walk the object graph along the reference field tables
    sweep:   collect unmarked slots; free slots distributed back to their carrier's free-slot stack by the block's fixed ownership (expanded below)
    advance the epoch, wake all waiters
```

In plain terms, the protocol works like this: once memory allocations climb to the threshold, every carrier is told to stop at a safe point; once all carriers are in place, the last to arrive runs the mark-sweep collection; when collection completes, every carrier is woken to get back to executing business code.

The initiator records, under lock, the number of threads currently executing bytecode as the denominator; during collection, newly arriving threads are first blocked at the condition variable and may continue only after registering an execution bit — nobody slips into collection carrying an unscanned stack. The stack roots in the root set come from two places: the evaluation stacks of all registered threads, and all suspended frames in the scheduler registry; both root classes are taken into the same critical section under the scheduler lock, guaranteeing that at the instant of collection no frame is mid-transit between the two. The collection threshold starts at 1024 slots and after a sweep is raised to at least twice the live-slot count — the more that lives, the sparser the collections. Frequency is under control, but pause length is not: marking cost is proportional to the size of the live set, so pauses grow with it — an acceptable trade-off under scripting workloads.

The takeaway against BEAM: the heap-sharing policy sits upstream of "which collection algorithm to use".

### 2. Multicore: three-stage lock shrinkage

💡 **Version-history note**: NLang 0.10.x (stage 0) had single-carrier run mode only — exactly one bytecode instruction executed at any instant, so a GIL **did not exist natively**, and mutex semantics were guaranteed by scheduler suspension points, much like Node.js's event loop in spirit. The three-stage GIL shrinkage described below is an **internal transitional iteration path taken while building multicore multi-carrier capability**: to bridge single-carrier to genuine multicore parallelism, a GIL was introduced along the way as a temporary stand-in, then dismantled step by step; **the current 0.11.x has removed the GIL entirely, with domain locks providing all concurrency protection**.

Once a bytecode VM opens up multicore, the Global Interpreter Lock (GIL) is the first bottleneck to handle. NLang's iteration path toward multicore shares its roots with CPython's step-by-step removal of the GIL: not one leap to fully lock-free, but a stage-by-stage shrinkage of the lock's protected scope.

[Transitional stage 1] GIL plus multiple carriers. Bytecode execution remains globally mutually exclusive under the GIL, but native calls declared blocking — C++ functions the host (the external program embedding NLang) registers with the VM, such as real file IO — release the GIL per protocol while other carriers keep making progress as usual. `nvm` (NLang's command-line runner) defaults to `min(4, hardware concurrency)` carriers, libraries default to 1, and the debugger is fixed at 1 to keep step-through execution deterministic. 4 is an engineering default: the command-line tool gets parallelism out of the box, capped at hardware concurrency, while the library default of 1 makes the embedding host opt in explicitly. It is not a hard architectural ceiling (a flag can raise it to 64), but the single-queue route has a ceiling: every dispatch dequeues under the scheduler lock, so with more carriers the dispatch itself serializes first and lock contention eats the parallel gains. Another order of magnitude of carriers would need per-processor local queues plus work stealing — the natural next step for the single-queue route.

[Transitional stage 2] The GIL shrinks to a single storage operation. The GIL retreats into the scheduler domain lock, guarding only the run queue, the context registry, and the timer table; storage operations are handed to five domain locks, and the bytecode between storage operations runs holding no lock at all — on the normal path most opcodes never touch a lock, and pure-computation stretches truly overlap across carriers.

[Transitional stage 3] The storage lock splits by domain into five. Domain locking — splitting locks by storage domain — is a general concurrency design pattern (see [Part 2](https://blog.csdn.net/DLite/article/details/169552814)); NLang's VM instantiates it as five: containers, synchronization primitives, streams, string maintenance, and allocator growth each hold their own lock; same-class operations serialize, different classes overlap, the acquisition order is fixed, and acquiring in reverse order terminates the program outright. Today the VM's internal storage concurrency protection runs mainly through this set of domain locks, plus a small amount of auxiliary concurrency logic. Object allocation instead goes through a per-carrier lock-free free list — one free-slot index stack per carrier, allocation pops one, and only an empty stack takes the growth-domain lock to append a whole block of 1024 slots — isomorphic to mimalloc's per-thread free tables (mimalloc is an allocator known for thread-local allocation) and the JVM's thread-local allocation buffer.

With all three stages complete, NLang has now removed the GIL entirely — the terminus of stage-by-stage shrinkage is making this global lock disappear outright. In other words, bytecode execution is no longer mutually exclusive under one global lock, and different carriers execute bytecode instructions in true parallel.

The third stage carries one explicit trade-off: reading and writing object fields takes no lock. Two carriers concurrently reading and writing the same mutable field is a data race — the reader may catch a transitional value mixing old and new, say one field already updated while another still holds its old value — but memory never corrupts. Put simply: several threads reading and writing the same object field at once won't crash the program outright with memory corruption, but business logic may read half-updated, wrong data. When business logic needs synchronization, use `Mutex`, a channel, or `AtomicInt` deliberately. Rather than make field access pay for a global lock, spell the semantics out clearly and hand them to the programmer. This, too, is a reminder that system design has to match the expected operating scale.

Below are benchmark results from an ordinary 2026 PC, meant to observe the performance gains from lock splitting: in a contention benchmark where two tasks send to and receive from each other across a single channel, channel throughput improved 22%~79% over the pre-split version — that span covers the benchmark's multiple configurations; for workloads heavy on blocking native calls, 4 carriers reached roughly 4x speedup.

### 3. Boundaries: carrier binding and reentrant evaluation

Everything above concerns execution inside NLang's bytecode. Special boundary cases appear once the VM calls an external C/C++ native function, or a nested evaluation takes place inside the VM.

The waits the scheduler cannot see all trace back to one gap: once an execution flow leaves the bytecode loop, the VM can no longer see its state. The monitor binding, cgo blocking, and FFI binding listed in [Part 2](https://blog.csdn.net/DLite/article/details/169552814) are three dialects of this one gap; the carrier binding that [Part 1](https://blog.csdn.net/DLite/article/details/169451720) discussed at the model level has the same root.

Running a blocking native call breaks into 4 steps:
1. Copy the arguments and the return value into temporary space on the C++ stack, and bring that space into the GC root set so the collector cannot reclaim it;
2. Save the virtual thread's frame stack into the context, release the domain locks, and deregister from the GC stop-the-world rendezvous count;
3. Run the external native C++ function — meanwhile other carriers run normally and GC collection proceeds normally;
4. When the native call returns, rejoin the GC rendezvous, retake the corresponding locks, restore the frame stack, and continue executing NLang code — the task is not thrown to the tail of the scheduling queue.

The other boundary case is reentrant evaluation — simply put, the code is running along and the VM temporarily nests in a short stretch of other NLang logic, such as calling a custom `toString` when printing an object. Task parking can happen during the nested run too; the nested scheduler takes care of it, and execution returns to the original spot when the nested piece finishes.

One more shape is unsupported: embedding NLang in the host program's C++ code and calling `call()` directly outside `run()` to execute a stretch of NLang — at that moment no scheduling carrier is running in the VM, and nobody pushes a suspension forward.

### 4. Closing

Looking back, GC strategy — the heap-sharing model above all — constrains a VM's concurrency from the bottom up. NLang chose a globally shared heap for scripting interop, and stop-the-world rendezvous collection with it. That is a model-level trade-off, unrelated to how good or bad the collection algorithm itself is: once the way the heap is shared is set, the shape and cost of collection are essentially set too.

The overall picture: the hard part of M:N virtual-thread GC and multicore concurrency is not merely picking one GC algorithm. A suspendable stack and parallel carriers impose a host of extra constraints on GC and on locking — constraints a single-threaded program never meets.

#### Reading supplement: quick glossary (appendix | not needed for the main line; skip freely if you have the background)

> Brief entries for some of the terms that appear in the post, gathered for quick lookup.

1. **Root set**: the starting points of the GC scan — global variables plus all unfinished stacks; objects unreachable from any root get collected.
2. **Mark-sweep**: a collection algorithm that first marks every live object, then sweeps the unmarked slots; NLang uses the non-moving, non-generational version.
3. **Stop-the-world rendezvous**: threads gather at safe points, and collection runs once all have arrived, with the program paused during collection.
4. **Safe point**: a check position where collection is allowed to pause a thread, usually placed at loop back-edges and function entries.
5. **Condition variable**: a synchronization primitive where a thread suspends waiting for some condition to become true, then resumes once woken.
6. **Data race**: several threads read and write the same memory at the same time with at least one side writing, and no synchronization constrains the order of the accesses.
7. **GIL (Global Interpreter Lock)**: a traditional VM's single global lock — only one thread may execute bytecode at any instant, sacrificing parallel capability to simplify the implementation; through its lock-splitting iteration NLang has now removed the GIL entirely.
8. **Domain lock**: a set of fine-grained locks split by function or storage area, replacing a single big global lock to raise parallelism in multicore scenarios.

This post reflects NLang 0.11.x and may change later.
Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
