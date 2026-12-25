---
slug: nlang-0-11-0-real-parallelism
title: "NLang 0.11.0: From Fake Parallelism to Real Parallelism"
date: 2026-11-04
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170044879
  date: 2026-11-04
translated: 2026-12-24
---

On October 28, 2026, 0.11.0 was released. The 0.10.0 post ended on one sentence: concurrency works, but multiple cores still don't. This release closes exactly that gap.

From 0.10.3 to 0.11.0 there were twenty-one releases in all, and the through-line is a single one: replacing the "fake parallelism" of the 0.10.0 era with the real thing. The global interpreter lock was split into five domain locks; the three primitives `Semaphore`, `ReentrantMutex`, and `AtomicInt` landed; `Promise` and `Future.selectAny` complete the Future story; and the debugger can now observe all concurrent contexts at once. On the language side there are two additions — initialization syntax and cross-module access — plus a batch of tightenings that move silent errors forward into compile time.

**Reading tip**: terms get a short explanation at first mention; if you only want the change list, the overview table and the breaking-changes list are all you need.

## At a Glance

| Direction | What this release brings |
| --- | --- |
| Parallelism | Pure-computation loops can run on several carriers at once (0.10.15); one storage lock split into five domain locks, with channel ping-pong benchmark throughput up 22%–79% (0.10.16) |
| Concurrency primitives | `Semaphore` became a built-in handle class (0.10.17); `ReentrantMutex` (0.10.21) and `AtomicInt` (0.10.22) entered the `concurrent` package; `WaitGroup` has been available since 0.10.3 |
| Future | `spawn` returns a result value (0.10.3); `Promise` manual completion source and `Future.selectAny` multi-way waiting (0.11.0) |
| Debugging | A breakpoint hit in any context pauses everything; `ndb` gained `threads` and `t <id>` (0.10.4); nide's debug page became a context tree (0.10.5) |
| Language | Struct constructors and field initializers, the full form of comma declarations, literal inference, cross-module field access (0.10.6–0.10.14) |
| Built-in classes | `Mutex`, `Semaphore`, `Thread`, the exception family, and `Object` moved to source declarations in a preset package (0.10.19) |
| Tightening | Explicit `thread` import, private fields, initializer entry shapes, module image format 2.8/2.9 |

## Read before upgrading: breaking changes

Each item below says two things: what happens to code that used to work, and what needs changing. Match yourself to a case: if you only write ordinary application code and never touched `thread.spawn`, upgrade directly — a rough read of these six items is enough; if your code already has concurrency, the first three need hands-on changes; if you write native modules in C++ yourself, only the last item concerns you.

**`thread` now needs an explicit import (0.10.3).** Through 0.10.1, `thread` was a reserved package name and `thread.spawn` worked directly; from 0.10.3 it is an ordinary standard-library package, so every file that uses `spawn`, `join`, `yield`, `id`, or `sleep` has to add an `import thread;` line.

**The module image format moved up two versions (2.8 in 0.10.6, 2.9 in 0.10.14).** Old `.ncu` files (the compiled-artifact extension) must be rebuilt with the new toolchain; running an old artifact directly is refused. When an exported module is rebuilt and its importers were not rebuilt along with it, the linker now reports an explicit error demanding a rebuild instead of silently binding to the wrong thing.

**Private fields can no longer be read from outside the class (0.10.6).** Reading a default-private class field through an instance is now rejected at compile time; fields that must be accessed from outside the class should be declared `public`.

**Wrong entry shapes in initializers became compile errors (0.10.9).** These forms used to lose data silently: `List<int> l = {x: 1};` dropped the key and took only the value, `Dict<string, int> d = {1, 2};` stored nothing at all, `S s = {"a": 1};` filled positionally by field declaration order, and the `a` in `{a: 1}` was treated as the string `"a"`. All of them are rejected now. The Dict identifier key came back in 0.10.10 as an expression key: `{a: 1}` now evaluates the variable `a`.

**Resolution changes from moving built-in classes to a preset package (0.10.19).** When a user root-level class shares a name with a built-in, every site now resolves to the user class — previously a bare `Semaphore()` construction still bound to the built-in version. Aliases like `using Semaphore = int;` can no longer override a preset name. A `catch` variable is visible only inside its own clause; declaring a same-named variable afterwards in the enclosing scope is an ordinary local declaration.

**Native modules from before 0.10.1 must be rebuilt (ABI v5).** This one only affects people who write their own C++ extensions. Native calls declared blocking now register under ABI v5, and old modules must be recompiled against the new ABI; the loader rejects old versions and provides no compatibility layer.

## From fake parallelism to real parallelism

### Where 0.10.0 started

0.10.0 already had real concurrency, but no real parallelism. The global interpreter lock (GIL) let exactly one carrier execute bytecode at any instant.

The lock went in for convenience: the VM's heap, containers, and string pool were not thread-safe, and one lock covering them all was the least error-prone way to write it. The price is that all concurrency queues on that single lock — no matter how many tasks the program starts, exactly one is ever running bytecode.

NLang's concurrency is not one thread per task. A context (also called a virtual thread) is a task; every `thread.spawn` call adds one, and a few thousand is unremarkable. A carrier is an OS thread — it is the one doing the work. The scheduler spreads a thousand-plus contexts over four carriers; when a context's turn comes, it borrows a carrier, runs a slice, and hands it back. A context handing the carrier back on its own and coming back once the waited-for condition holds is called parking. Without that spreading — one OS thread per context — a thousand contexts would mean a thousand threads, each carrying a real stack and real switching cost, and the program would be crushed by scheduling before any work got done.

So 0.10.0's state was: concurrency real — a thousand-plus contexts all making progress; parallelism fake — exactly one running bytecode at any instant. What this release set out to do was swap that "fake" part, piece by piece, for the real thing.

### 0.10.15: pure computation goes first

Code that touches no shared state was released first. Loops and computations inside a context that touch no heap object, no string, and no container no longer execute under a lock; code that reads or writes objects still runs serially.

```
import thread;
import io;

void crunch() {
    int total = 0;
    for (int i = 0; i < 1000000; i = i + 1) {
        total = total + i;
    }
    io.print("done ${total}");
}

int main() {
    Thread a = thread.spawn(crunch);
    Thread b = thread.spawn(crunch);
    thread.join(a);
    thread.join(b);
    return 0;
}
```

The two `crunch` runs share no state, so their loops can overlap. This step changed no observable semantics — a single-carrier program's output is byte-for-byte unchanged — it only lets pure-computation contexts scale with the carrier count instead of running one at a time.

### 0.10.16: one lock becomes five

The remaining storage lock was split by domain. The single exclusive lock became five: containers covers array and dictionary add/remove/update, synchronization primitives covers the wait queues of locks and semaphores themselves, streams covers file and terminal I/O, string maintenance covers the string pool, and the allocator covers asking the OS for memory. These data kinds do not interact, each holds its own lock, and operations in different domains never block each other. Object field reads and writes take no lock at all; memory allocation goes through a per-carrier private free list.

Domain locking — splitting locks by storage domain — is a general concurrency design pattern, not a NLang invention. NLang's VM currently protects the concurrency of its internal storage mainly through domain locks, instantiated as these five; alongside them sit a small amount of auxiliary concurrency logic, such as the per-carrier private free list and the brief lock-free window during a park hand-off.

The split does not change ordering within a domain: operations in one domain are still serial, what disappears is cross-domain waiting, and the queues inside a domain form up as before. In a benchmark where two contexts pass messages back and forth over a channel (the usual ping-pong), throughput rose 22% to 79% over the pre-split numbers.

### Shared semantics get defined

After the split, the semantics of "several carriers touching one object at once" had to be pinned down. 0.10.16's definition: once an object is shared across carriers — through a `spawn` argument or a channel — concurrent field reads and writes constitute a data race; the consequence is that a read may see a value in an intermediate state, but the memory structure is never corrupted. Where mutual exclusion is needed, coordinate with `Mutex` yourself; containers, strings, and streams are serialized by the VM and can be shared freely.

```
import concurrent;
import thread;
import io;

class Counter {
    public Mutex gate;
    public int value;
    public void bump() {
        for (int i = 0; i < 10; i = i + 1) {
            gate.lock();
            value = value + 1;
            gate.unlock();
        }
    }
}

int main() {
    Counter c = Counter();
    c.gate = Mutex();
    Thread a = thread.spawn(c.bump);
    Thread b = thread.spawn(c.bump);
    thread.join(a);
    thread.join(b);
    int total = c.value;
    io.print("value ${total}");   // always 20
    return 0;
}
```

Strip the `lock`/`unlock` calls and this code still neither crashes nor corrupts memory, but the final value may come in under 20 — one context may read a `value` that is another's half-updated old copy. The same race in C++ is undefined behavior, and the compiler may assume it never happens; here it is bounded to "reads a transitional value," with the language backstopping the worst case.

### Native calls and the lock hand-off

Here "native" means a function implemented in the host language (C++) for NLang to call; the host is the program that embeds the NLang runtime.

For a native call declared blocking, the calling context parks, and the domain locks it holds are released while it waits — waiting while holding a lock means no other carrier will ever get that lock, the most classic deadlock shape. Non-blocking natives are not allowed to wait, and host-registered callbacks are always handled under the blocking protocol. A native module author therefore knows the constraints the lock system places on them: stepping around the protocol is stepping around the entire concurrency protection.

### Determinism

With multiple carriers, the interleaving order of contexts is not fixed. The single-carrier default also provides determinism: the same program produces the same interleaving every run.

Program correctness relies only on the happens-before guarantees provided by synchronization operations (one operation's result being visible to another). `join`, channel send/recv, lock/unlock, and semaphores all provide this guarantee. The `spawn`/`join` pair is the easiest to get wrong: context A spawns B and then joins on it; data written by B is guaranteed to be read fresh by A once `join` returns.

```
import thread;
import io;

class Writer {
    public int data;
    public void run() {
        data = 42;
    }
}

int main() {
    Writer w = Writer();
    Thread t = thread.spawn(w.run);
    thread.join(t);
    int seen = w.data;
    io.print("after join: ${seen}");   // always 42
    return 0;
}
```

### Under the hood: measurement, dequeue, and collection

**Measurement baseline.** 0.10.5 gave the locks two internal counters (the CHANGELOG calls them white-box counters, meaning the VM itself can read the waiting data inside): cumulative GIL wait time and contention count (other waiters were already queued when acquisition began). Throughput changes before and after a modification now have a baseline to compare against, instead of relying on feel.

**Dequeue policy.** Queue fairness lands on dequeue order: a context that has waited a long time must never be passed over forever. 0.10.4 specifies that when a carrier dequeues, it scans a fixed-length window at the head of the queue and prefers, among the contexts in that window, the earliest-queued one that has previously run on this carrier; a context that has never been scheduled matches any carrier; only when the window holds no match does it take the head. Each dequeue consumes exactly one entry, so no context stays queued forever, and with a single carrier every entry in the window matches — the queue stays strictly FIFO.

**Garbage collection.** Before collecting, all carriers advance to their next safepoint — a place where they can pause safely with object state intact — three kinds: function entry, loop back edge, and `spawn`. The last carrier to arrive runs mark-and-sweep; with every carrier stopped, the collection takes no domain lock at all (introduced in 0.10.12, extended to multiple carriers in 0.10.15, and domain-lock-free since 0.10.16).

Contexts parked on a channel recv or a `join` need care too. The GC decides what is alive by starting from roots and following references all the way down — anything reachable counts as live; roots are the starting points guaranteed still in use, such as locals on a frame and global variables. The result a parked context is waiting for is still in the VM's hands, never stored into any variable, so under this rule it would look like garbage — the scan therefore treats not-yet-retrieved result slots directly as roots: keep a thing a while longer rather than collect it by mistake (0.10.16).

The collection threshold also gained back-off (0.10.12): it rises to the larger of the storage area's historical peak size and twice the live set, so workloads that allocate short-lived objects at high frequency no longer trigger collection at every safepoint.

## Concurrency primitives, completed

### Channel capacity and close (0.10.3)

`Channel(n)` bounds the buffer; `send` parks when the buffer is full, and waiting senders wake in FIFO order. `close()` first drains the buffer, then wakes the remaining waiters with `ChannelClosedException`. Previously, once a channel closed, `recv` returned `null`, and receivers could not tell "no data yet" from "no more ever"; now close is a catchable broadcast signal, and the close-as-broadcast pattern — receivers ending their loop with `try`/`catch` — works out of the box.

```
import concurrent;
import thread;
import io;

class Receiver {
    public string name;
    public Channel<int> feed;
    public int got;
    public void run() {
        while (true) {
            try {
                int v = feed.recv();
                got = got + v;
            } catch (ChannelClosedException e) {
                io.print("${name}: closed");
                break;
            }
        }
    }
}

int main() {
    Channel<int> c = {};
    Receiver r1 = Receiver();
    r1.name = "R1";
    r1.feed = c;
    Thread t1 = thread.spawn(r1.run);
    for (int i = 1; i <= 5; i = i + 1) {
        c.send(i);
    }
    c.close();          // one close, every receiver wraps up at once
    thread.join(t1);
    return 0;
}
```

`Channel<int> c = {};` omits the capacity, which means unbounded.

### WaitGroup: waiting on a batch (0.10.3)

`add` registers a count, tasks call `done()` as they finish, and `wait` parks until the count reaches zero — the same shape as Go's tool of the same name. It needs no `Thread` handles, which suits the dispatch-a-batch-then-wait-for-all pattern.

```
import concurrent;
import thread;
import io;

class Job {
    public WaitGroup wg;
    public void work() {
        io.print("working");
        wg.done();
    }
}

int main() {
    WaitGroup wg = WaitGroup();
    wg.add(2);
    Job a = Job();
    a.wg = wg;
    Job b = Job();
    b.wg = wg;
    Thread ta = thread.spawn(a.work);
    Thread tb = thread.spawn(b.work);
    wg.wait();
    thread.join(ta);
    thread.join(tb);
    io.print("batch done");
    return 0;
}
```

### Semaphore: capping concurrency (0.10.17)

`Semaphore(n)` caps how many tasks enter a stretch of code at once. Once the permits are gone, `acquire()` parks, and waiters wake in FIFO order. `release()` hands the permit straight to the waiter at the head of the queue; the caller need not hold a permit, and the count may exceed its initial value — the same semantics as Java and Python; `tryAcquire()` is a non-parking probe that never stalls, safe to call even from code the VM re-enters, such as callbacks and string formatting.

```
import concurrent;
import thread;
import io;

class Downloader {
    public Semaphore slots;
    public void fetch() {
        slots.acquire();
        io.print("start download");
        thread.sleep(10);
        slots.release();
    }
}

int main() {
    Downloader d = Downloader();
    d.slots = Semaphore(3);        // at most three tasks enter at once
    Thread a = thread.spawn(d.fetch);
    Thread b = thread.spawn(d.fetch);
    Thread c = thread.spawn(d.fetch);
    Thread e = thread.spawn(d.fetch);
    thread.join(a);
    thread.join(b);
    thread.join(c);
    thread.join(e);
    return 0;
}
```

Four tasks compete for three permits, so one always queues at `acquire()`. With the default single carrier, tasks already run one at a time, so this output shows no sign of the cap; raise the carrier count and you will see the fourth stuck at `acquire()`. The manual's Semaphore page has an example for each of the three uses: rate limiting, signal flags, and polling.

### Registration and parking must stay separate (0.10.18)

`acquire()`'s wait has two steps: first register in the wait queue, then actually park. The separation exists to avoid the lost wakeup where a waiter is already registered yet misses its wake-up.

The handoff along this path was tightened once in 0.10.18. For a waiter that is registered but not yet parked, the releasing side delivers a stamp on its registration record, consumed synchronously when the waiter re-checks; only a fully parked waiter is handed off by a wakeup. Sending an extra wakeup on the stamp path is redundant — the registrant's re-check consumes the stamp synchronously and does not depend on it. Worse, the scheduler lock does not guarantee fairness, and a late wakeup would land on some unrelated park that this waiter later performs on a different synchronization primitive, wrongly marking a still-unpermitted context runnable.

What 0.10.18 fixed were two entry points of one and the same pattern: `unlock` and `release` had both been crossing the line, while the stamp path and the wakeup path are meant to have disjoint responsibilities. From three carriers up, tests manifested as more tasks inside the critical section than there are permits (three getting through a `Semaphore(2)`), occasional `Mutex.unlock without holding the lock`, and lost-permit deadlocks — all with the same root. Day-to-day `acquire()`/`release()` code never hits these; they only exist under multiple carriers.

A redundant wakeup is not belt-and-braces; it is a defect source.

### ReentrantMutex: allowing re-entry (0.10.21)

When the same context locks repeatedly, the held count goes up one per lock and down one per unlock, releasing only at zero. Composite methods and methods that recurse into themselves therefore no longer deadlock against themselves.

```
import concurrent;
import thread;
import io;

class Service {
    public ReentrantMutex gate;
    public int count;

    public void outer() {
        gate.lock();
        this.inner();       // inner locks the same mutex again: count increments, no suspend
        count = count + 1;
        gate.unlock();
    }

    public void inner() {
        gate.lock();
        count = count + 10;
        gate.unlock();
    }
}

int main() {
    Service s = Service();
    s.gate = ReentrantMutex();
    Thread t = thread.spawn(s.outer);
    thread.join(t);
    int amount = s.count;
    io.print("count ${amount}");   // 11
    return 0;
}
```

The same pattern on a plain `Mutex` deadlocks outright, and its self-reentrance deadlock report stays, as a signal of a composite-method design mistake. Both locks are kept, for different reasons: `Mutex` makes the problem show itself the first time, `ReentrantMutex` leaves a way out where composition is genuinely needed.

### AtomicInt: a counter that needs no mutex (0.10.22)

Counters, flags, and sequence numbers no longer have to detour through coarse-grained mutual exclusion: `load`, `store`, `compareExchange` (CAS), plus a family of get-old-write-new methods in Java's `getAndX` naming style. No method ever parks.

CAS is compare-and-exchange: the new value is written and true returned only when the current value equals the expected old one; otherwise nothing changes and false comes back. `compareExchange(0, 1)` is therefore the only atomic read-check-write compound, and it expresses once-only initialization naturally.

```
import concurrent;
import thread;
import io;

class Bumper {
    public AtomicInt counter;
    public void bump() {
        int i = 0;
        while (i < 2500) {
            counter.addAndGet(1);   // read-modify-write in one step, no lost updates
            i = i + 1;
        }
    }
}

int main() {
    Bumper b = Bumper();
    b.counter = AtomicInt(0);
    Thread a = thread.spawn(b.bump);
    Thread c = thread.spawn(b.bump);
    thread.join(a);
    thread.join(c);
    int total = b.counter.load();
    io.print("counter ${total}");   // always 5000
    return 0;
}
```

## Future, Promise, and selectAny

Future has existed since 0.10.3; Promise and selectAny are new in this release.

### spawn brings back a result value

Hand `thread.spawn` a function with a return value and no arguments, and what comes back is a `Future<T>`, not a `Thread`. A Future is a voucher saying "the value isn't computed yet, but it is definitely coming"; if it isn't ready when `get()` asks, `get()` waits right there.

```
import thread;
import io;

int heavyCompute() {
    io.print("task: computing 6*7");
    return 6 * 7;
}

int main() {
    Future<int> f = thread.spawn(heavyCompute);
    io.print("main: free to run until the value is needed");
    int answer = f.get();
    io.print("main: future delivered ${answer}");
    return 0;
}
```

`get()` blocks for the value; when the task failed, it re-raises the original exception object at the caller, with `message` and `backtrace` intact. `isDone()` is a non-parking query. Several contexts may take the value from the same Future, and each is woken.

There is no `await` keyword here. The calling function does not need to be declared async, and functions down the call chain do not have to change their signatures along with it; in async/await languages that marker infects the whole call chain, a problem this design does not have. `f.get()` sits directly inside an expression, and the code still reads sequentially.

### Promise: values that do not come from spawn

When the value comes from an external event callback, or several producers converge on one result, `Promise` completes a Future by hand. `Promise()` creates the completion source, and `future()` yields the matching `Future<T>` view; `complete(value)` completes atomically under the scheduler lock — the first call takes effect, the rest return false; `completeExceptionally(e)` completes with an exception; any context may call either.

```
import thread;
import io;

class Waiter {
    public Promise<int> p;
    public void fire() { p.complete(42); }
}

int main() {
    Promise<int> p = Promise();
    Future<int> f = p.future();
    Waiter w = Waiter();
    w.p = p;
    Thread t = thread.spawn(w.fire);
    int value = f.get();
    io.print("got ${value}");
    thread.join(t);
    return 0;
}
```

The implementation reuses the machinery Future already had: behind a Promise sits a context that is never scheduled; completing writes the result and wakes the waiters, and no scheduling mechanism was added for it.

### selectAny: waiting for whoever finishes first

`Future.selectAny(futures)` takes an array of Futures and parks until any one of them completes, returning the index of whoever arrives first. If several members are already complete, the smallest index wins; a failure counts as "arrived" too, with the exception deferred until `get()`; the array may contain duplicate members, and tasks not selected keep running.

```
import thread;
import io;

int sourceSlow() { thread.sleep(60); return 30; }
int sourceFast() { return 20; }

int main() {
    Future<int> a = thread.spawn(sourceSlow);
    Future<int> b = thread.spawn(sourceFast);
    Future<int>[] arr = [a, b];
    int winner = Future.selectAny(arr);
    int total = a.get() + b.get();
    io.print("winner ${winner}, total ${total}");   // winner 1, total 50
    return 0;
}
```

Illegal arguments — an empty array, a `null` member — raise runtime errors; a context waiting on its own Future is an uncatchable fatal error. With selectAny, the old pattern of spawning one waiter per source and funneling them through a channel still works, but the same shape now collapses into a single static call.

### Unobserved failures are no longer silent

When a task started by `spawn` ends with an uncaught exception and is never observed by `join` or `get()`, there used to be no report at all and the program exited normally. Now, at the end of the run, stderr gets one line per unobserved task:

```
NLang VM: spawned task ... failed with uncaught ... (never joined)
```

Same thinking as Python's Task exception was never retrieved. Failures already observed through `join` or `get()` stay silent, and the exit code does not change.

## Debugging across contexts

A breakpoint hit in any context now pauses everything: the debugger freezes all carriers, and timers that expire during the pause are deferred until after the resume. 0.10.4 added `threads` and `t <id>` to `ndb`: the former lists every context with its state and position, the latter switches focus. The `bt` (call stack), `frame`, and `info locals` (local variables) commands that follow all act on that focus, and parked frames are inspectable just the same.

```
$ ndb prog.ncu
Stopped: prog.main (prog.n:14)
(ndb) threads
  0  parked-chan-recv  prog.main (prog.n:14)
* 1  runnable@0  run (prog.n:6)
(ndb) t 0
* 0  parked-chan-recv  prog.main (prog.n:14)
(ndb) bt
#0  prog.main (prog.n:14)
```

![nide paused on a breakpoint in conc_semaphore.n: the context list, call stack, and variable windows after a breakpoint hit freezes every context](/assets/img/nlang-0-11-0-real-parallelism/88ef844aa22048febd159c75ac68c6c7.png)


Each `threads` row gives the focus marker, id, scheduling state, and innermost frame position; `runnable@0` means carrier 0 is executing it, and `parked-chan-recv` that it is parked on a channel recv. For a context with an `@carrier` suffix, at a stop its frames sit on the carrier's call stack and cannot be inspected; they have content only after it suspends or terminates.

nide's debug page became a context tree in 0.10.5: one context per row, the state carrying a carrier-number suffix such as `Parked(c2)`, with the current position shown on the row as well; clicking a row switches both the inspection target and the stepping target at once. Stepping a selected parked context lets the other contexts keep running, and once it wakes it stops at the next statement. Every pause automatically moves focus back to the context that triggered it.

## The language side: initialization syntax and cross-module access

The language features below landed in the same batch of releases as the concurrency features.

### Structs and declarations

Structs gained constructors, field initializers, and constructor overloading, and named arguments work when initializing one. The same batch brought static methods and static constants on interfaces, plus `<<=` and `>>=`.

```
import io;

struct Point {
    int x;
    int y;
    public Point(int a, int b) {
        x = a;
        y = b;
    }
}

int main() {
    Point p = Point(2, 3);          // constructor: x takes 2, y takes 3
    Point q = Point{x: 4, y: 5};    // assemble by name
    int px = p.x;
    int qy = q.y;
    io.print("${px} ${qy}");       // 2 5
    return 0;
}
```

After a comma, every declaration item may use the full form of the first item (0.10.7). `int a[3], b[2] = [4, 5];` is legal, and each pair of brackets belongs only to its own variable; in `int a[3], b;`, `b` is a plain int and does not inherit the array type from what came before.

### Literals

Array literals infer their element type with no type written, so `[1, 2].length()` just works, and `foreach (int x in {1, 2, 3})` is legal too. Dict keys may be any expression, no longer restricted to string literals; keys evaluate before their values, entries go left to right, and a duplicate key overwrites with `set()` semantics (0.10.10).

### Cross-module access

Public fields of an imported struct can now be read and written, and assembling by field name follows:

```
lib.Vec v = {x: 1, y: 2};
```

Enums are reachable whole — the type, member values, member methods, and `toString`. For cross-module overloads with the same name and the same parameter count, the call site completes the selection by argument type, and linking binds the call to the selected overload's record in the exporting unit instead of reporting an ambiguity; when an exported module is rebuilt and an importer's artifact goes stale, the linker errors out explicitly and demands a rebuild.

### A batch of tightenings

These changes share one trait: data was being lost or reshaped in silence. A keyed entry in a List initializer dropped its key, an unkeyed Dict entry simply vanished, the `a` in `{a: 1}` was treated as the string `"a"`, and string keys in struct initializers filled fields positionally — all of them are compile errors now (0.10.9). Reading a private field from outside is likewise rejected at compile time (0.10.6). The Dict identifier key was re-allowed in 0.10.10 as an expression key, evaluated as the variable, no longer silently read as a string.

A scripting language's looseness should not be paid for in silently lost data.

## Built-in classes become source declarations

`Mutex`, `Semaphore`, `Thread`, the exception family, and `Object` used to exist as compiler-synthesized internal classes with their signatures hidden in the implementation. 0.10.19 rewrote them into a preset package shipped with the toolchain and imported automatically into every build: the constructor parameter lists and method sets are exactly what the source declares, and hover, go-to-definition, and completion treat them as ordinary declarations. An empty class body `class Thread { }` is now legal too.

Same-name precedence was unified along with it. When a user root-level class is named `Semaphore`, type references, construction sites, and member lookups every one resolve to the user class — construction used to still bind to the built-in version. `using` aliases can no longer override preset names. A `catch` variable's scope is confined to its own clause; the `backtrace` of an exception thrown by user code is now readable and returns an empty list instead of raising a runtime error on first read.

## Other changes

- The `thread` package moved to an explicit `import thread;` (0.10.3, breaking change); the module image format went up two versions (v2.8, v2.9), and old artifacts need recompiling with the new toolchain.
- `examples/` gained eight concurrency examples — spawn and join, Future, a channel pipeline, Mutex, Semaphore, WaitGroup, close-broadcast shutdown, and a carrier-count demo — all wired into the example test gate; the concurrency chapter was rewritten around "which tool for which task" (0.10.11).
- The user manual's 190 pages were audited line by line against real behavior: every code sample actually compiled and run, and the expected diagnostics of error examples checked word for word against the original (0.10.13).
- Two fixes to run-shutdown cleanup (0.10.12): a carrier still parked inside a blocking native call would pollute the next run's GC root set and scheduling state — it is now checked by run token (a number incremented each run), and a token mismatch exits quietly; GC root registrations for concurrent blocking natives are removed per owner instead of truncating each other.

## References

The mechanisms this post touches on are developed across the six parts of the Implementing a Concurrent Language series:

- [Part 1](https://blog.csdn.net/DLite/article/details/169451720)
- [Part 2](https://blog.csdn.net/DLite/article/details/169552814)
- [Part 3](https://blog.csdn.net/DLite/article/details/169618102)
- [Part 4](https://blog.csdn.net/DLite/article/details/169735225)
- [Part 5](https://blog.csdn.net/DLite/article/details/169837599)
- [Part 6](https://blog.csdn.net/DLite/article/details/169937936)

## Getting and updating

- Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
- Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

This post reflects NLang 0.11.0 and may change later; versions from 0.10.3 onward are on the releases page.

## Closing

Back to the judgment from 0.10.0: concurrency real, parallelism fake. 0.11.0 pushed the "fake" back a stretch — pure computation now scales with the carrier count, while object-heavy operations still wait on finer locks. A second line ran alongside: the language no longer guesses intent in silence; where data used to vanish without a word, the compiler now refuses at compile time.

If you have written concurrency code with locks scattered everywhere that hangs once in a hundred runs and never shows where, what this release wants to do is close that uncertainty down: either the compiler stops you, or the runtime leaves definite behavior to chase at run time.
