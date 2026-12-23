---
slug: concurrency-impl-2-locks-and-atomics
title: "Implementing a Concurrent Language (Part 2): Locks and Atomic Operations"
date: 2026-10-30
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/169552814
  date: 2026-10-30
translated: 2026-12-23
---

"Locks are slow" is a common stereotype among developers, but the real performance gap comes from two very different execution paths: the contended and the uncontended. With typical 2026 desktop numbers: in the uncontended case, acquiring a lock is just one hardware atomic instruction updating the lock state — the kernel is never entered — at a cost of a few dozen CPU cycles. Once contention appears, the flow switches to the slow path of queuing, kernel sleep, and waiting for the wakeup. The two paths differ by roughly two orders of magnitude: the fast path is tens of nanoseconds; the slow path can reach several microseconds.

> **Reading guide**: this post is written for readers interested in virtual machines and concurrency internals. You will get the best reading experience if you know the basics of threads and locks; unfamiliar terms get short inline explanations, so newcomers can follow the main line too. A compact glossary of the OS-level terms sits in the appendix at the end — feel free to skip it if you have the background.

[Part 1 of this series](https://blog.csdn.net/DLite/article/details/169451720) covered how the various concurrency models store the suspended execution state. This post dissects the fast and slow paths of a lock, then presents NLang's user-facing locks, semaphore, and atomic integer, and the runtime's underlying mechanism built on five domain locks.

### 1. The fast path: one instruction that never sleeps in the kernel

The fast path rides on the CAS (Compare-And-Swap) atomic instruction — a hardware primitive for modifying shared memory without contention. If the memory's current value equals the expected old value, it is updated to the new one; the hardware guarantees the whole operation is atomic, uninterruptible by other CPU cores. A lock's fast path uses exactly this atomic read-modify-write to flip the lock state from free to held: success means you hold the lock; only failure routes into the queueing logic.

Cross-core atomicity is underwritten by the CPU's cache-coherence protocol. The whole flow never traps into the kernel — and so never pays any system-call overhead.

### 2. The slow path: cheap sleep, and no starvation

Contention means putting an execution flow to sleep. Issuing system calls for every sleep is expensive, so Linux handles this with `futex` — a user-kernel hybrid lock mechanism where most logic runs in user mode, entering the kernel only to sleep and to be woken. The wait queue hangs directly off the memory word associated with the lock; the kernel steps in only when actual sleeping or waking is needed, and the overwhelming majority of fast-path logic stays in user mode. What this design saves is precisely the cost of bouncing between user mode and kernel mode. Application code runs in user mode; the OS kernel manages hardware resources; entering the kernel requires a system call — and that is the main cost of sleeping. Windows' counterpart is `WaitOnAddress`, much the same design idea.

Before actually sleeping in the kernel, there is one more trick: spin first — do not sleep immediately, but retry the lock in a tight loop. Go's `sync.Mutex` in normal mode has the waiting goroutine do a short spin, betting that the holder will release soon. Only if the retries still fail does it join the wait queue.

Spinning boosts throughput but has a side effect: a newly arrived goroutine can keep snatching the lock, while waiters who have queued for a long time rarely get a turn. Go's answer is the starvation mode: once any wait has exceeded 1 millisecond, the lock switches to strict FIFO — newcomers cannot jump the queue, and the lock is granted only to the head of the queue. When the acquiring waiter turns out to be the last in the queue, or its own wait was under 1 millisecond, the lock switches back to normal mode. Two scheduling policies inside one lock — the classic throughput-versus-fairness trade-off.

Java's `synchronized` takes a different implementation route. A critical section is a code region admitting only one thread at a time. `synchronized` encodes the lock state inside the object header, with multi-level state transitions: from unlocked, to a thin lock spinning on CAS, up to a heavyweight monitor; at heavyweight, waiters sleep in the monitor's queue.

Early JDKs also had biased locking — betting that most locks are repeatedly acquired by the same thread, and saving some CAS operations on that bet. But in modern workloads lock holders change often, and revoking the bias became unaffordable; JDK 15 disabled it by default, and later versions removed it outright. Locks can upgrade from thin to heavyweight, but hardly ever downgrade. Once a lock sits in heavy contention for long, it stays heavyweight — which is where the industry advice "don't use `synchronized` directly for hot locks" comes from.

### 3. The critical fork: does the kernel thread sleep, or the virtual thread?

The M:N scheduling model — M virtual threads multiplexed onto N carrier threads, the carrier threads being the OS threads that actually execute code — runs into a core decision here (see [Part 1](https://blog.csdn.net/DLite/article/details/169451720)). When a lock is contended, should we park the virtual thread, or just block the underlying carrier?

Blocking the carrier outright is the simplest to implement, but the price is steep: with many virtual threads fighting over one lock, the entire carrier pool clogs, and the process loses all scheduling capacity. Go and Loom both do interception instead: on contention, the object being **parked — suspending the execution flow in place (see [Part 1](https://blog.csdn.net/DLite/article/details/169451720))** — is the virtual thread; its execution context goes into the scheduling structure, and the carrier moves on to other work. When the lock is released, only the corresponding virtual thread is woken.

Loom has a historical pinning gap. In JDK 21, `synchronized` blocks and JNI native calls are not intercepted: a virtual thread waiting inside them pins its carrier along with it. JDK 24's JEP 491 completes the interception of the `synchronized` path. Go's cgo has the same phenomenon: a goroutine entering C code blocks its carrier with it. NLang's FFI faces exactly the same problem — a wait the scheduler cannot observe can only sleep the carrier as well.

### 4. When you don't need a lock

Does maintaining a global counter really require locking? Not necessarily. The update logic for a single memory word can be done with a CAS retry loop: read the old value, compute the new state, attempt the CAS write, and on failure start over. Java's `AtomicInteger`, Go's `sync/atomic`, and Rust's `AtomicUsize` are all written this way.

But the approach has limited applicability: it protects a single update of a single word. Read-modify-write logic that touches multiple fields, or critical sections containing complex business logic, must be guarded by a lock.

A money transfer is the classic example: you must first check account A's balance, then modify both A and B. CAS protects a single field; between the check and the write, other flows can still touch A's data — this scenario requires a lock. The core test: can the critical-section logic collapse into a single CAS on a single word?

### 5. NLang's implementation: from single carrier to domain locks

#### Synchronization primitives and locks in users' hands

First, distinguish two classes of lock objects to avoid confusion later. One class faces application developers — the four primitives introduced below, created and called by business code. The other class protects the virtual machine's internal runtime storage. The NLang VM uses the general concurrency engineering pattern of **splitting locks by storage domain**, carving its state into five independent storage domains; this post calls the locks in that pattern **domain locks** for short. **Today the NLang VM's internal storage is protected primarily by these domain locks, plus a small amount of auxiliary concurrency logic.**

Splitting locks by storage domain is a general concurrency design pattern: instead of one giant global lock, shared data is divided into non-interfering storage domains, each with its own lock, and acquiring multiple locks always follows a fixed order. The pattern is not VM-specific — databases, OS kernels, even upper-layer business services use it. Application code can borrow the idea too, splitting per-subsystem locks to relieve contention.

Inside NLang, the application-level `Mutex` and the VM's domain locks stand in a construction relationship: the `Mutex` your business code uses is merely a record in a VM-side table, and that record's safe mutation is guaranteed by the corresponding domain lock.

| Aspect | Locks in programmer code | Domain locks inside the VM |
| --- | --- | --- |
| Who creates them | created in user code | shipped with the VM at startup |
| Who takes and releases | explicit user calls | performed automatically by the VM |
| How many | as many as you like | exactly five |
| What they protect | the user's own shared data | the VM's internal storage |

At the public API level, NLang exposes four synchronization primitives.

- `Mutex` has three core methods. `lock()` acquires the lock — if it is already taken, the current execution flow parks and waits; `unlock()` releases it, handing it preferentially to the longest-waiting task in the queue; `tryLock()` attempts acquisition, returning false immediately on failure, never waiting.
- `ReentrantMutex` keeps the same interface as Mutex, additionally allowing the holder to acquire repeatedly. If a function already holding the lock calls another function that needs the same lock, a plain Mutex self-deadlocks; the reentrant lock recognizes its holder by counting and permits re-acquisition.
- `Semaphore(n)` manages a pool of permits. `acquire()` takes a permit, waiting when none is available; `release()` returns one — if waiters exist, the permit is handed over directly, bypassing the counter; `tryAcquire()` attempts without waiting, returning false on failure.
- `AtomicInt` serves the shared-integer scenario. Constructed with an initial value, it supports `load()`, `store()`, `incrementAndGet()`, and `compareExchange(expected, newValue)` — the last being exactly the CAS capability from section 1.

#### From single carrier to many: lock state moves into a side table

NLang's lock implementation traces back to the era when only a single carrier ran. At that point the VM had exactly one execution flow at a time — not even atomic instructions were needed. An `ownerId` flag plus a wait queue, with plain memory reads and writes, was sufficient. Acquiring a lock was checking whether `ownerId` was free and writing in your own id; releasing reset the flag or handed the lock to a waiter. With no other execution flow in existence, no one could tamper with the state.

With multiple carriers supported, NLang faced the same choice as Go and Loom: on contention, park the virtual thread and let the carrier schedule other tasks. The implementation idea is also akin — wait queues and wakeup logic all live in user-mode scheduling structures. Go and Loom hang the waiting coroutine on the runtime's internal queue; NLang uses a dedicated side table.

The application-level `Mutex` is not a lock variable in ordinary memory — it corresponds to an entry in that side table. The side table is the VM's dedicated registry for built-in objects of all kinds (List, Dict, locks, channels, streams). Business scripts hold only handles — integer IDs allocated by the VM — through which the real state is located in the side table. All lock-related state lives in the side-table entry:

```
MutexSlot {
    int ownerId;                     // -1 = free; otherwise the holder's context id
    std::deque<SyncWaiter> waiters;  // the wait queue, FIFO (first in, first out)
}
```

The queue is a `std::deque`: waiters enqueue at the tail, hand-off pops from the head — cheap at both ends, never moving existing elements. A `std::vector` would need to shift the whole array on every pop from the front. Safe mutation of these two fields is guaranteed by the VM's domain lock. The `Mutex` itself is only the data record being mutated — it carries no locking capability of its own. The side table of synchronization primitives is protected by one of the five domain locks; the full breakdown comes below.

Two layers of sleep logic must be distinguished here. When a business lock makes you wait, the virtual thread merely parks — no OS sleep is triggered; the task hangs on the side table's wait queue, and the carrier goes off to schedule other tasks. futex's role shifts accordingly: above it was the kernel-mutex slow path; in interception mode the lock wait stays entirely in user mode, and futex is needed only when the whole carrier pool idles, to let the OS threads sleep. NLang actually uses the C++ standard condition variable for that logic. How carriers sleep and wake belongs to the scheduler; later posts cover it.

Here comes a seemingly contradictory point: even the fast path of a user lock must take a domain lock. The domain lock is itself an ordinary lock — uncontended, it too runs the atomic fast path — and its critical section contains only a few memory accesses that almost never contend. Layering an extra lock-free CAS on top brings no gain, only implementation complexity. So the implementation chooses simplicity: no explicit CAS here. The trade-off is real, though: every lock, semaphore, channel, and atomic-integer operation in the process funnels through this one domain lock. Single-threaded or compute-heavy workloads never feel the contention; under many carriers hammering the primitives, this lock becomes the bottleneck. Some scalability is traded for maintainability.

#### The two-phase parking handshake: closing the race window

The genuinely hard part of the implementation is a race window. A waiter has just registered in the queue but has not finished parking — and an unlock happens now. What then? Waking it is premature: it is not yet asleep. Not waking is fatal: it is about to park, and the wakeup signal would be lost forever. NLang solves this with the two-phase parking handshake.

Parking moves the virtual thread's frame stack into a context object and yields the carrier. The context holds the virtual thread's complete execution state; for this post, knowing the container exists is enough. At registration the waiter is tagged `kPending` ("registered"); afterward two things can happen: at the recheck it transitions to `kCommitted` ("fully parked"); or an unlock finds it still `kPending` and stamps it `kAcquired` — no parking needed, the task continues in place.

```
lock(mutex):                                // user program
    inside the sync-primitive domain lock:  // the VM's internal lock, not the user's Mutex
        if ownerId is free: write yourself in, return        // fast path
        waiters.push_back({self, kPending}) // register; domain lock released at block end
    the scheduler marks this context as parking (still revocable at this point)
    take the domain lock again and recheck your own entry:   // recheck and commit under the same domain lock
        still kPending → set kCommitted, release the domain lock
            then park outside the lock, yielding the carrier   // VM moves the frame stack into the context; carrier runs another virtual thread
        already stamped kAcquired → delete the entry, release the domain lock, continue in place  // unlock happened in between; the lock is already mine
unlock(mutex):                              // user program
    inside the sync-primitive domain lock, find the first still-living waiter:
        kCommitted (already asleep) → dequeue and hand over ownership; wake only after releasing the domain lock
        kPending (not yet asleep) → hand over ownership, stamp kAcquired, do not wake
        no waiters → set ownerId to -1, release the domain lock
```

For a waiter that has not finished parking, unlock needs no wakeup — just the `kAcquired` stamp; the task sees it at its recheck and runs on. Only fully parked tasks need waking. Both the stamping and the parking commit happen under the same domain lock, so the ordering cannot scramble. If unlock sees `kPending` first, it stamps; the waiter later reads the stamp at recheck and continues. If the waiter commits to `kCommitted` first, unlock takes the wake branch. The two halves are deliberately asymmetric: `lock()` cannot know the lock's state, so it checks and registers; `unlock()`'s caller by definition holds the lock, so it only needs to find the next recipient.

This scheme also embodies a throughput-versus-fairness choice. NLang goes with permanent hand-off: no spinning, and no queue-jumping by newcomers — equivalent to Go's starvation mode permanently on. Not spinning is a practical decision: a carrier that spins could instead be scheduling other virtual threads — possibly including the very holder about to release the lock. Parking and waking both happen entirely in user mode, with no user-kernel transitions, so spinning buys little. The cost: every unlock with waiters pays one extra wakeup-scheduling overhead, but queue order is strictly preserved — simplicity wins again.

The remaining three primitives are small extensions on this base machinery. `ReentrantMutex` adds a count field: the holder's repeat acquisitions increment it; `unlock()` decrements, and only at zero does the real release and hand-off happen, with the count reset for the new holder. `Semaphore(n)`'s `release()` hands the permit directly to a waiter if the queue is non-empty — it never goes into the counter first, so newcomers cannot jump; only with no waiters does it write the counter. `tryLock()` and `tryAcquire()` never park — failure returns immediately, and the upper layer decides what to do.

`AtomicInt`'s implementation is special: it does not use `std::atomic`, but a plain `int32_t`, with the domain lock serializing read-modify-write operations. Two reasons: `std::atomic` objects cannot be copied or moved, while the side table grows and reuses entries — the type doesn't fit; and with the domain lock already serializing, an atomic instruction would be redundant. This is not a cheap trick — the domain-lock critical sections are very short — and the external behavior matches a standard atomic. Note also that no `AtomicInt` method ever parks, so it is safe to use inside a `Mutex`-held critical section without any risk of parking mid-way. From a carrier thread's perspective, the uncontended cost is still tens of nanoseconds; under contention it waits briefly on the domain lock.

#### Five domain locks: splitting the giant lock into small squads

The NLang VM ended up with five domain locks rather than one giant global lock, out of a plain observation: the overwhelming majority of the VM's internal storage operations share no data dependencies.

The VM maintains three classes of storage internally. Class instances and array objects live in a slot array on the heap — one slot per object, the handle being the slot's index. New objects prefer taking slots from the carrier-local free-slot stack; when the stack empties, the allocator appends a batch of 1024 fresh slots — an action called growth. Built-in objects — List, Dict, locks, channels, streams — live in the side table, whose C++ arrays grow their own length under the owning domain's lock, outside the growth domain's business. String objects have their own dedicated table, with slot allocation and growth mirroring the heap slot array.

The early multi-carrier version used one global lock for all VM storage operations. Plenty of completely unrelated operations — one carrier appending to a List, another writing to a file stream — still had to queue, and lock contention ate the multicore parallelism. So object storage was split by category into mutually independent domains, each with its own `std::mutex`:

- containers: List/Dict structure maintenance and element reads/writes
- synchronization primitives: the side table and wait queues for mutexes, semaphores, channels, atomic integers
- streams: the read/write state of byte streams and file streams
- string maintenance: lazy string concatenation, materialized on first access, plus the constant-string cache
- growth: batch slot expansion by the allocator

Operations across different domains run in true parallel; only same-domain access queues. One might ask: why not reader-writer locks for the many unrelated Lists inside a domain? A reader-writer lock must maintain a reader count, making its fast path more expensive; most domain-lock critical sections are a few memory accesses, with growth the only heavy case. Weighed out, the reader-writer lock's gains don't cover its complexity.

The split raises a new problem: some operations need several domain locks at once. Take `list.add(1)`: the developer wrote no lock, but the VM takes the container domain lock automatically (its internal memory management requires it). One exception: single-field native reads and writes of an object are atomic and need no extra lock. Once a program has called `thread.spawn` anywhere, it runs in a multi-carrier environment — the VM cannot statically prove the object is concurrency-free, so it locks by default. A global "sequential mode" flag could theoretically skip the domain locks, but an uncontended domain lock is already very cheap, and special-casing it buys little.

`dict.keys()` is the classic multi-lock scenario: it must create a List to hold the result. It first tries the carrier-local free stack; when that empties, it triggers allocator growth. The whole operation takes the container domain lock first, then acquires the growth domain lock midway.

```
dict.keys():                   // the user calls it; everything below is the VM's own doing
    enter the container domain lock:
        create the new List instance: when the object-heap free-slot stack is empty
            enter the growth domain lock      // the second lock, acquired nested
                append a fresh block of slots
            exit the growth domain lock
        register each key into the List's element storage
    exit the container domain lock            // last acquired, first released
```

Nested acquisition is legal, but the order must be fixed. Two threads acquiring in opposite directions produce the classic deadlock: thread A holds the container lock and waits for the sync-primitive lock; thread B holds the sync-primitive lock and waits for the container lock — a standoff.

NLang keeps a bitmask of the domain locks the current thread holds — one bit per domain. Before each acquisition it checks: if the thread already holds a later-order domain and now wants an earlier-order one, that is a reverse acquisition — it prints a diagnostic and calls `std::terminate`. Terminating at the moment of the mistake beats post-mortem deadlock debugging. The string-maintenance and growth domains are leaf domains — their operations never acquire other locks — so they can never join a deadlock cycle.

Reacquiring an already-held domain passes straight through, with an internal nesting-depth counter preventing self-deadlock.

One more constraint tightly bounds how long domain locks are held: lock granularity is a single storage operation — List/Dict element reads and writes, lock state changes, string processing. The string-maintenance domain's long-string expansion is one of the few time-consuming operations, but as a leaf domain it blocks only string work. Inside `unlock()` logic, the domain lock protects only the queue lookup and the hand-off bookkeeping; the wakeup runs after the lock is released — never park while holding a domain lock, to avoid hogging it.

These constraints together support the earlier design: the domain-lock critical sections are short enough that `AtomicInt` can serialize through them, and `lock()`'s fast path taking a domain lock adds no meaningful cost.

You can see the lock implementation iterating with the runtime's capabilities. A single carrier needs only bookkeeping flags; multiple carriers bring locks; growing contention brings the domain split. Upper-layer developers need none of these details — they call the interfaces `Mutex` provides. Uncontended, the fast path is cheap; contended, the virtual thread parks without blocking the carrier. Domain-lock bookkeeping and lock-order checking all belong to the runtime.

### 6. Closing

A lock's performance bottleneck lives mostly in the contended slow path; on a 2026 desktop, the uncontended fast path costs only a few dozen CPU cycles. NLang's user-facing locks are built on the VM's internal domain locks: developers use the familiar `lock()`/`unlock()` interfaces, while wait queues, race windows, and deadlock-avoidance lock ordering are all managed by the runtime. When a carrier thread enters condition-variable sleep — and the full internal structure of a context — will be covered in later posts.

#### Reading supplement: quick glossary (appendix | not needed for the main line; skip freely if you have the background)

> Only the minimal definitions needed for this post; not a textbook. Dig deeper with OS references.

1. **CAS (Compare-And-Swap)**: a hardware atomic instruction. Compares the memory's current value with an expected old value and writes the new value only if they match; used for uncontended modification of shared variables.
2. **futex**: Linux's user-kernel hybrid lock primitive. Most logic runs in user mode; a system call happens only when a thread truly sleeps or wakes, reducing kernel-transition overhead.
3. **Carrier thread**: in the M:N scheduling model, the real OS thread that executes bytecode; the virtual thread is the VM-level execution unit, multiplexed and migrated across carriers.
4. **monitor**: an OS-level synchronization object; Java's `synchronized` heavyweight mode relies on a monitor for thread waiting and wakeup.

This post reflects NLang 0.11.x and may change later.
Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
