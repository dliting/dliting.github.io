---
slug: concurrency-impl-5-timers-and-scheduler
title: "Implementing a Concurrent Language (Part 5): Timers and the Scheduler"
date: 2026-11-02
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/169837599
  date: 2026-11-02
translated: 2026-12-24
---

Under virtual threads, `thread.sleep` doesn't simply put an OS thread to sleep. It parks the virtual thread and yields the carrier (the OS thread responsible for running virtual threads) so other tasks can keep executing. `setTimeout` and Go's `time.After` do the same park-then-wake routine.

There are two real implementation problems here. When a system holds a large number of timers at once, how the data structure is organized decides whether insertion and expiry wakeups become performance bottlenecks; and the order in which the scheduler hands tasks to carriers decides whether a concurrent run can be reproduced. This post compares the two mainstream timer data structures, then walks through the design trade-offs behind NLang's scheduler. The M:N model and the parking concept are covered in [Part 1](https://blog.csdn.net/DLite/article/details/169451720), and the context concept in [Part 2](https://blog.csdn.net/DLite/article/details/169552814).

**Reading guide**: if you run into an unfamiliar term while reading, the concept appendix at the end explains them; feel free to skip it as long as the main line stays clear.

### 1. Timers: min-heap or timing wheel

A sorted linked list is the intuitive idea — keep the timers ordered by expiry time. But insertion costs O(n): double the timer count and insertion gets twice as slow, so it can't hold up once the number grows, which is why it rarely makes it into production.

In production, the min-heap is one of the mainstream choices. The soonest-to-expire timer always sits at the top of the heap; insertion and deletion are both O(log n) — doubling the data adds only a little to the operation count — and reading the nearest expiry time is O(1), a fixed single step. libuv uses a binary heap; the Go runtime gives every logical processor (P) its own 4-ary min-heap. The 4-ary choice comes down to the CPU cache: the cache moves data in chunks of tens of bytes (cache lines), and a 4-ary tree has only half the levels of a binary tree, so fetching one timer round-trips half as many cache lines. A cancelled timer is first given a zombie mark, and the marks are swept in bulk once enough pile up — cheap deletion, deferred cleanup — buying throughput under workloads that create and cancel at high frequency. With timer counts in the tens of thousands to hundreds of thousands and expiry times arbitrarily distributed, the min-heap is usually the default choice.

If the business can tolerate some loss of timing precision, the hashed timing wheel is the better choice. Its structure looks like a clock face, slotted by expiry time. The pointer advances one slot per tick, and whatever timers hang in the slot it lands on get executed; inserting just hangs a timer in the right slot — O(1). The Linux kernel's timer wheel, Netty's `HashedWheelTimer`, and Kafka's historical hierarchical timing wheel all use it. The price: precision is capped by the tick granularity, precise far-future expiries are not supported, and anything beyond the wheel's range falls into a slower overflow structure. The wheel only pays off when timers are massive in number, second-to-millisecond-level error is acceptable, and creation and cancellation are frequent — connection timeouts, heartbeats.

Choosing between a heap and a wheel is fundamentally a trade-off between an exact O(log n) cost and an approximate O(1) cost, decided by the workload's timer scale and precision constraints.

### 2. The scheduler: three architectures

The global single queue is the most straightforward: every runnable task sits in one queue protected by one lock. The whole implementation is simple, but lock contention becomes a source of performance pressure; with modest task counts and infrequent wakeups it is entirely sufficient.

When the global lock becomes the bottleneck, the industry widely adopts local queues plus work stealing. Go's GMP (see [Part 1](https://blog.csdn.net/DLite/article/details/169451720)), BEAM, Tokio, and Java's ForkJoinPool all follow this idea. Each logical processor maintains a private queue and prefers its own tasks, exploiting cache warmth; when a processor goes idle, it steals tasks from the tail of other processors' queues. The scheme gets both cache locality and load balancing, but the implementation complexity is high: the stealing logic has to be lock-free, task starvation has to be handled, and the local queues have to be coordinated with the global queue. Go forces a check of the global queue every 61 schedulings so that some tasks don't go a long time without running.

The event loop is a completely different route, represented by Nginx, Node, and the browser. There is no multi-threaded lock contention, but a single slow callback blocks the entire loop.

No scheduling architecture is absolutely perfect; the choice has to match the workload's expected concurrency scale, and NLang's scheduling design is built on exactly that consideration.

### 3. NLang's scheduler: simple, but not simplistic

NLang picks the global single queue, then applies several detail-level optimizations tuned to its runtime's own scale constraints. The library defaults to 1 carrier, and the command-line runner caps at 4 — the same line of thinking behind the lock-granularity trade-off in [Part 2](https://blog.csdn.net/DLite/article/details/169552814).

The user-facing scheduling entry points are few. `thread.sleep(ms)` moves the current context (a suspendable, resumable unit of execution) into the timer table and puts it back on the run queue when it expires; `thread.yield()` sends the current task to the back of the queue. Waiting operations like `join` and `get()` reuse the two-phase parking handshake protocol introduced in [Part 2](https://blog.csdn.net/DLite/article/details/169552814); once a task is woken, the run queue dispatches it the same way as any other.

To squeeze as much CPU-cache benefit as possible out of a single queue, NLang implements a wakeup-affinity window. The queue is a `std::deque` under the hood, holding only 4-byte context ids rather than whole context objects. Each context carries a stamp with the number of the carrier that last ran it (the `lastCarrier` stamp). When a carrier takes a task, it scans at most the first 8 entries of the queue, preferring tasks that once ran on this carrier or have never run at all. If nothing in the window qualifies, it simply takes the head of the queue. The fixed scan cap of 8 keeps the scanning cost bounded and keeps tasks from starving. With a single carrier the affinity logic is entirely inert: the queue degrades to pure FIFO with no extra cost.

Which container backs the registry is not a performance question but a memory-safety one — pick the wrong container and every pointer embedded in frames dangles. The context id doubles as the container index, and `push_back` never moves existing elements; that is exactly why `std::deque` was chosen. When a derived task must hand its result back to another context, it relies on a direct pointer embedded in the root frame, pointing at that context's storage cell inside its registry entry (the pointer is `externalResult`, the cell is `resultCell`). Swap the registry for a `std::vector` and a single reallocation dangles every one of those pointers. The same goes for the address `join` waits on: while a context is parked, its frame data stays resident in the registry. GC root-set scanning (the root set is where the garbage collector starts looking for live objects) and the debugger walking call stacks both read this registry directly, with no extra layer of indirection.

The timer thread is lazily initialized. It is created on the first `sleep` call and then stays resident for the program's entire lifetime. With no timers it blocks; with pending timers it sleeps until the nearest expiry; if a timer with an earlier expiry is inserted mid-sleep, it wakes early and recomputes the sleep time. On expiry it marks the context runnable and pushes it onto the run queue, releasing the lock before waking a carrier. At NLang's target scale a plain linear array is enough for the timer table; an entry is just (context id, expiry time). Carriers also process expired timers at scheduling-quota points, so timers advance normally without depending entirely on the timer thread.

One edge case must be handled: every task in the system is blocked and no potential wakeup source remains. NLang doesn't let the program hang silently — carriers run a deadlock check before going to sleep. The check fires when four conditions hold at once: the run queue has no pending tasks; the timer table is empty; no blocking native call is in flight; every active carrier is about to enter an idle wait.

Two kinds of situations skip the deadlock verdict. A blocking native call can itself produce wakeup events, and nested dispatch inside the VM creates new work too. The `main` function needs no special handling either: if `main` is runnable it is on the run queue, and an empty queue means `main` can no longer make progress. After `main` returns, a termination flag is set, all carriers are woken to exit their loops, and parked contexts are simply discarded. Implicitly waiting for all background tasks to finish would let one sleeping background task keep the script from exiting; Go made the same trade-off.

### 4. Determinism is the scheduler's hidden perk

FIFO paired with a scheduling quota brings a rather unusual runtime property: for every 1000 loop back edges executed, a scheduling check fires, and the carrier is yielded only when other runnable tasks exist.

Under the default single-carrier configuration, and without `sleep` or blocking native calls, the same input produces a completely deterministic concurrent execution interleaving. Test code can assert the execution order directly, not just check the final synchronized result. The Go scheduler deliberately scrambles execution order and cannot offer this; asyncio is close to deterministic in practice but gives no formal guarantee. Once multiple carriers are enabled, ordering determinism no longer holds, and correctness rests on the happens-before relations established by `join`, channels, and locks.

This paragraph covers the exact ordering of the quota check and is implementation detail; skip to the next paragraph if you only want the result. The scheduling-quota check sits at the loop back edge, the point where `OP_Jump` jumps backwards. The order is fixed: handle the GC safepoint first, then rewrite the program-counter resume point, and only then make the scheduling-quota decision. The resume point must be rewritten first. If the quota triggers a park while the program counter (pc) still sits on the jump instruction, the task re-executes the loop after resuming, keeps hitting quota exhaustion, and never moves forward.

Whether other runnable tasks exist is judged purely by whether the run queue is non-empty, with no reference to the GIL wait count. Folding the wait count into the decision runs straight into the convoy effect CPython once hit: a crowd of threads waiting on the same lock, woken in a batch when it releases, each running briefly and blocking again — wake and sleep over and over, spinning the CPU for nothing. Yielding the carrier is essentially just one park: the task lines up at the back of the queue like any other task, with no special privileges.

Deterministic execution also pays off in debugging. When any context hits a breakpoint, all execution pauses. The timer thread still advances normally — expired tasks are marked runnable and queued — the carriers just stop taking new tasks. After execution resumes, the expired tasks run off in expiry order; a breakpoint never scrambles timer timing. The `threads` command in `ndb` (the command-line debugger) walks the registry directly, showing each context's state, carrier ownership, and top of stack; `t <id>` switches the step-debugging target, and the IDE's debug panel also browses suspended call stacks over the same registry.

One more thing: if a background task throws an exception and nothing catches it via `join`, the error is printed to stderr at exit. This corresponds to the well-known Python pitfall of `Task exception was never retrieved`; NLang handles it up front.

### 5. Closing

Looking back, the data structures a scheduler picks and the order in which it hands tasks out directly decide whether a concurrent program can be reproduced.

NLang's design is not an attempt at a universal, do-everything scheduler. Built on a small carrier count, the global single queue plus the loop-back-edge quota delivers reproducible concurrent interleavings in the single-carrier case; enable multiple carriers and that determinism disappears.

These advantages come from the scale constraint, and so does the price: once task volume grows, lock contention on the global queue becomes the bottleneck, and the scheduling architecture would need to be re-evaluated.

#### Reading supplement: quick glossary (appendix | not needed for the main line; skip freely if you have the background)

> Brief explanations of some of the terms that appear in this post, for quick lookup.

1. **Context / carrier**: NLang calls one suspendable, resumable execution a context; the carrier is the OS thread that runs it, and one carrier can take turns running several contexts.
2. **Complexity notation (big-O)**: a notation for how the operation count changes as the data grows — O(1) is a fixed count, O(log n) grows slowly, O(n) grows linearly.
3. **Min-heap**: a priority-queue data structure whose top is always the soonest-to-expire timer; insertion and deletion are both O(log n).
4. **Zombie mark**: a cancelled timer is flagged as dead and left in place for now; enough marked entries are cleaned up in one batch, amortizing the deletion cost.
5. **Timing wheel**: a timer structure slotted by expiry time; a pointer scans slot by slot, insertion is O(1), and precision is capped by the slot granularity.
6. **Work stealing**: the load-balancing technique of multi-queue schedulers — an idle processor steals tasks from other processors' queues.
7. **GMP**: Go's runtime scheduling model — G (goroutine), M (OS thread), P (logical processor).
8. **happens-before**: a basic rule of the concurrent memory model, defining the visibility order between two operations.
9. **Convoy effect**: many waiters queued on the same lock, woken collectively when it releases, each running briefly and blocking again — start-stop over and over.
10. **Back edge**: the backward jump at the end of a loop — the usual check point for GC safepoints and scheduling quotas.
11. **Safepoint**: a check point where global operations such as garbage collection are allowed to pause threads, typically placed at function entries and loop back edges.

This post reflects NLang 0.11.x and may change later.
Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
