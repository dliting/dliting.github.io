---
slug: concurrency-impl-4-futures-promises
title: "Implementing a Concurrent Language (Part 4): Future/Promise and Multi-way Waiting"
date: 2026-11-01
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/169735225
  date: 2026-11-01
translated: 2026-12-24
---

Asynchronous programming keeps running into the same handful of practical problems. A background task runs somewhere else — how do we get its result back? The task throws an exception — how does that travel across the task boundary? And what different implementation strategies exist for consuming a result? Future/Promise is the general abstraction built for exactly this cluster of problems. JavaScript's `Promise`, Java's `CompletableFuture`, C#'s `Task`, Rust's `Future`, NLang's `Future<T>` — the names differ, but the underlying structures are remarkably close: one state field plus a set of waiters. The state comes in three flavors: not yet done, done (carrying a return value), failed (carrying an exception). The waiter list can hold registered callbacks or already-suspended execution flows. When the task completes, you write the state and then wake every waiting object in turn. This post takes that abstraction apart, walks through the three ways of consuming a result — polling, callbacks, and parking — and then covers one distinctive design decision in NLang: the Future object stores no state of its own; its state is hosted inside the virtual thread's context. M:N scheduling and the parking concept are covered in [Part 1](https://blog.csdn.net/DLite/article/details/169451720).

**Reading guide**: if a term looks unfamiliar, the concept appendix at the end has short explanations — and feel free to skip it as long as it doesn't block the main line.

### 1. Three States Plus a Waiter List

For the same Future object, the result can be consumed three different ways — polling, callbacks, or parking — and the styles may be mixed freely.

Polling calls `isDone` for one state check and returns immediately, which suits lightweight status checks inside an event loop.

The callback mode registers a piece of logic up front, telling the runtime to run that code when the task completes; control flow moves into the callback.

The parking mode suspends the current execution flow on the spot and resumes from the suspension point once the task completes. This is the approach the M:N family (Go, Loom, NLang — see [Part 1](https://blog.csdn.net/DLite/article/details/169451720)) adopts.

Stackless-coroutine environments like C#, Rust, and JS cannot suspend an execution flow in place. The compiler uses `await` to split the original function into a state machine that simulates the same effect, at the price of the coloring constraint (see [Part 1](https://blog.csdn.net/DLite/article/details/169451720)).

C#'s `Task` paired with `Awaiter` packages this logic into syntactic sugar. Running `await t` first checks `IsCompleted`; if the task has not finished, the current execution state is saved, control returns to the caller, and the `OnCompleted` callback is registered inside the Task. When the wakeup arrives, the saved state is restored and execution continues. The state-machine example in [Part 1](https://blog.csdn.net/DLite/article/details/169451720) corresponds exactly to this compilation scheme.

JS's `Promise.then` pushes the callback onto the microtask queue — also a registration of where to resume. The difference is that what runs after the wakeup is not a restored frame of the original function but a separate callback function. Callback hell, and the pain `async/await` was created to relieve, both stem from this style of control-flow transfer.

### 2. Promise: A Future You Complete by Hand

The Promise pattern splits write permission from read permission: the Future reads the result, the Promise writes it.

In JavaScript the two are one object, with the executor argument of `new Promise` doing the writing; Java's `CompletableFuture` exposes both ends to the caller; in the Rust/Tokio ecosystem the role is simulated with a oneshot channel — the sender is the Promise, the receiver the Future.

This pattern fits results that do not come from an ordinary background task: external event callbacks, adjudicating a race between several tasks, cross-language bridging. When several completion requests arrive at once, only the first takes effect and later writes are simply ignored — a rule implementations generally follow.

### 3. Multi-way Waiting: race and all

`Promise.race`, `CompletableFuture.anyOf`, and NLang's `Future.selectAny` implement the same race logic. The common recipe: register a waiter on each Future in the group, and wake the waiting side as soon as any one task completes. Whether the remaining tasks keep running or get cancelled is handled differently by different languages.

The opposite is the join semantics behind `Promise.all`, Java's `allOf`, and NLang's `WaitGroup` (or repeated manual `join` calls): execution blocks until every task has finished. A WaitGroup is a counting utility for waiting out a batch of tasks; it gets its own section below.

The multi-way wait itself is not complex — the core is registering the waiter on every target Future and letting whichever task finishes first trigger the handler. The cost of a race grows in step with the number of Futures.

### 4. NLang's Implementation: The Future Has No State Machine of Its Own

With the generic behavior covered, let us look at the interface NLang exposes to developers. Calling `thread.spawn(f)` starts a background task and returns at once. If the passed function f has no return value you get a `Thread` handle, and `thread.join(t)` waits for the task to finish; if the function does return a value, what comes back is a `Future<T>`.

`Future<T>` exposes two core operations. `get()` takes the result, parking the current execution flow if the task has not finished; if the task failed, the exception produced inside the task is rethrown as-is. `isDone()` never waits — it only reports whether the task has produced a result.

`Promise<T>` lets the user build a result source by hand: `complete(v)` sets a success result, `completeExceptionally(reason)` marks a failure, and `future()` returns the read handle. Of repeated calls to the completion methods, only the first takes effect; every later call simply returns false. `Future.selectAny(array)` waits on a group of Futures and returns the index of whichever task produces a result first.

Here NLang makes a distinctive design choice. A `Future<T>` object maintains no state field of its own. The three states — not done, finished, failed — live directly in the context of the virtual thread backing the spawned task. That context holds the virtual thread's complete execution state — frame stack, state flags, result slots — all stored inside the scheduler registry.

The `Finished` and `Failed` flags are written into the context's state field; the result value sits in the context's 8-byte `resultCell` slot. The three outward-facing types `Future<T>`, `Promise<T>`, and `Thread` have exactly the same internal shape: a context-id handle and nothing else.

The "state + waiter list" structure from the earlier sections is stored in two pieces. The state lives in the target task's context; the waiting information lives in the waiter's own context. When an execution flow parks, it records a `parkHandle` pointing at the target context id in its own context. The wakeup logic walks the scheduler registry and finds every waiter whose `parkHandle` points back at the current context. Hosting state in the task's own context removes the need for multiple state copies and the risk of a copy disagreeing with the truth.

The return-type decision of `thread.spawn` is made twice — once at compile time and once at runtime — and the two pieces of logic must agree. The compiler extracts the type T from `func<T>`: when T is void it infers `Thread`, otherwise `Future<T>`. At runtime the real return type of the called function decides which outward object to create, and the result-type information is recorded in the context. When the GC scans the stack, that flag tells it whether `resultCell` holds an object reference; if it does, the slot is traced into the root set.

`get()` is direct blocking retrieval, split into three execution branches. If the target's state is `Finished`, the 8 bytes of `resultCell` are copied into the local value slot and the call returns.

If the target's state is `Failed`, the original exception object is rethrown untouched. The exception itself is a heap object and the context holds only its heap index, so the instance thrown after the wakeup is exactly the same one. Its message and backtrace were already built at throw time and survive the task boundary intact.

If the task has produced no result yet, the call registers its destination address — which points inside its own parked frame, and frames keep a stable address while resident in the registry — and then parks. The whole frame stack moves into the context, yielding the carrier thread.

Task completion runs a fixed sequence: mark the task done, copy the result to every parked waiter's registered destination, then wake all waiters. After being woken, the flow does not re-execute the function's logic — the program counter is still sitting at the `get()` call site.

The failure branch's "restore the entry and rethrow" logic reuses the same mechanism as the channel-close broadcast described in [Part 3](https://blog.csdn.net/DLite/article/details/169618102). The exception handle is written into the context being woken and thrown when that task resumes execution, with the call-site position untouched. From the developer's side it looks exactly as if this `get()` call threw the exception directly.

JavaScript is far more permissive here: a rejection can carry a string or any other arbitrary value, and correctness of the failure type rests only on coding conventions, with no help from the type system.

### 5. Promise, selectAny and WaitGroup: Where Primitives End

An ordinary Future is driven by a spawned background task, while `Promise<T>` lets the user control the completion timing by hand, and its implementation is a bit special. A `Promise<T>` is essentially a context born in the undecided state. It is registered in the scheduler registry, and GC root scanning, join waits, and failure reporting all treat it as an ordinary virtual-thread context. The difference: its initial state is undecided, it has no executable code frames, and it never enters the run queue.

The entire `complete` sequence is protected by the scheduler lock. Checking the undecided state, transitioning the state, delivering the result, and waking the waiters together form one atomic sequence. Two concurrent `complete` calls automatically fall into order; the later one sees that the state is already decided and returns false immediately. Calling `future()` on the same context repeatedly produces several independent read handles that all share one task state.

For multi-way waiting, `Future.selectAny(futures)` uses a registration strategy unlike the textbook one. Instead of attaching a waiter list to every target Future, it stores a copy of the target list in the waiter's own context, with a fixed cap of 64 entries.

The cap of 64 comes from plain engineering judgment. Real workloads rarely build very large wait sets, and when they do it usually signals that the business logic deserves a second look. The registration lives in the waiter's context and gets walked whenever any target task completes; keeping it under 64 entries makes the register-and-scan cost negligible.

When any target task completes, the scheduler scans the registry and finds the waiters whose context list contains that task. The first task to finish wins the race: its index is written into the waiter's value slot and the whole target list is cleared. The registrations for the remaining tasks simply expire — no per-target unsubscribe needed.

Go's `select` instead actively unsubscribes from every queue once a winner emerges. Under a global-lock model the two schemes are equivalent. A task that already failed also counts as "decided": `selectAny` just returns its index and never throws on its own; fetching the actual exception is the developer's next `get()` call.

Besides `selectAny` races, the other common batch-completion tool is `WaitGroup`. Curiously, it is not built into the virtual machine as a kernel primitive at all: it is implemented in the standard library `concurrent` package on top of the existing base primitives, in just over thirty lines.

```
class WaitGroup {
    private int m_pending;
    private Mutex m_gate;
    private Channel<int> m_done;
    public void add(int n) {
        m_gate.lock();
        m_pending = m_pending + n;
        m_gate.unlock();
    }
    public void done() {
        m_gate.lock();
        m_pending = m_pending - 1;
        m_gate.unlock();
        m_done.send(1);
    }
    public void wait() {
        bool pending = true;
        while (pending) {
            m_gate.lock();
            pending = m_pending > 0;
            m_gate.unlock();
            if (pending) { m_done.recv(); }
        }
    }
}
```

Internally it keeps one counter, one `Mutex`, and one unbounded `Channel<int>`. `add` increments the counter under the lock; `done()` decrements it inside the lock and signals after releasing the lock; `wait()` parks at `recv()` until the counter reaches zero.

The signal is sent outside the lock, so extra signals can occur — but they cause no harm. Every time `wait()` wakes, it re-acquires the lock and re-reads the real count, returning only once the count is truly zero. A spurious signal costs one extra check and nothing else.

Usage follows the Go WaitGroup habits: call `add` before `wait`, and match each counted increment with one `done`. One extra `done` wakes waiters early; a missing `done` leaves a waiter parked forever. NLang's scheduler can detect these unsourceable waits and report the deadlock on its own, so the program never hangs in silence. As a rule: if logic can be expressed cleanly at the language level, do not sink it into the VM kernel.

### 6. Closing

The Future/Promise abstraction adapts to wildly different concurrency models: 1:1 threads, M:N virtual threads, event loops. What separates implementations is mostly the shape of the waiting entity.

NLang hosts task state in the virtual thread's context and keeps no separate state copy on the Future object, sidestepping the inconsistency risk of multiple copies. The choice simplifies the object exposed to users, but ties the implementation tightly to the scheduler registry — a trade specific to an M:N virtual-thread runtime. Even in a scenario like multi-way waiting, the choice among register, scan, and cleanup strategies visibly shapes runtime behavior and cost.

#### Reading supplement: quick glossary (appendix | not needed for the main line; skip freely if you have the background)

> Short notes on some terms used above, for quick reference.

1. **Polling**: repeatedly checking completion status without blocking or parking.
2. **Callback**: a function registered to run after completion, instead of suspending the current execution flow in place.
3. **Coloring constraint**: the compile-time constraint of stackless coroutines — `await` only inside `async` functions, propagating along the call chain.
4. **oneshot channel**: a channel variant that carries exactly one message and is finished after that send.
5. **parkHandle**: the target task's context id recorded inside a waiter's context, used to locate the parked execution flow on wakeup.
6. **Context**: the complete execution state of a virtual thread — frame stack, state flags, and result slots.

This post reflects NLang 0.11.x and may change later.
Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
