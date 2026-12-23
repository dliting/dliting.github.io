---
slug: nlang-0-10-0-concurrency-infrastructure
title: "NLang 0.10.0: Concurrency Infrastructure"
date: 2026-10-27
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/169267566
  date: 2026-10-27
translated: 2026-12-23
---

Most people who have written interpreters know: the hard part of coroutines/virtual threads is never wrapping a `yield` — it is whether you can safely freeze and resume the entire call stack at an arbitrary execution point. NLang 0.10.0 replaced its underlying recursive interpreter with an on-heap frame-stack machine, and delivered virtual threads, a Mutex, and a Channel — a complete set of concurrency primitives.

This release's through-line is concurrency: the language gained virtual threads, `Mutex`, and `Channel<T>`. To support these capabilities, the execution engine was rewritten from a recursive interpreter into a frame-stack machine. The preceding 0.9.1 through 0.9.9 did the groundwork: the `nlang` script runner went live, the embedding entry points were completed, and a batch of semantic problems that used to blow up at runtime got intercepted at compile time.

This post first explains why concurrency justified touching the execution engine, then looks at the new language capabilities, then dissects the internals of the concurrency primitives, and finally walks through the 0.9.x releases.

### Why concurrency justified rewriting the execution engine

Most scripting languages implement the interpreted language's function calls via the host language's recursion: each interpreted call makes the interpreter recurse once more. Earlier NLang did the same — the interpreted call stack sat directly on top of the C++ call stack. That is simple and fast, but the price is that execution state is locked inside the C++ stack — a C++ stack cannot be moved, copied, or serialized as a whole, so the interpreter can only maneuver at function-call boundaries; it cannot stop in the middle of an instruction.

Concurrency demands stopping at arbitrary points: `sleep` may fire three levels deep in nested calls, and the context that called it must yield, freeze in place, and later resume precisely from that same instruction. For that, the call stack itself must be movable data.

Three proven approaches exist: give each coroutine its own C stack (the Lua-coroutine route); make the stack a copyable, growable structure that the runtime relocates (Go goroutines); or compile each function into a resumable state machine, eliminating the call stack entirely (Python generators). All three roads work, each with its own tax: stack-boundary handling, stack-copy overhead, or per-call state-machine overhead.

NLang took a fourth route, closer to the textbook model: the interpreter no longer recurses; a dispatch loop drives an explicit chain of frames. Every call frame stores locals, the instruction pointer, and the `try`/`catch`/`finally` handler chain — all on the heap. Suspending a context means moving its frame chain from the run queue to a wait queue; the whole call stack freezes as-is, with no stack copying and no state machines; on resume, the dispatch loop continues from the frozen frame's instruction pointer. Even exception state survives: sleep inside a `catch` block, and a bare `throw;` afterwards still re-raises normally.

That is what the "virtual" in "virtual thread" means: an NLang context is not bound to an OS thread; many contexts share one OS thread (the carrier) to run. CPython 3.11 moved frame objects onto the heap and reduced C-stack recursion — the same underlying idea; frames-on-the-heap is becoming consensus among interpreter builders.

### The scheduler: determinism first

With freezable contexts, a scheduler had to come with them. The 0.10.0 scheduler makes a deliberate trade-off.

Scheduling is FIFO round-robin: contexts queue up, and each context checks its quota only when it reaches a loop back-edge (an instruction jumping back to the loop head); only when the quota is spent and other contexts are waiting does it yield. With a single running context, the execution path is identical to the old version — the scheduler effectively stays out of the way.

Why not preemptive time slices? Timed preemption makes the interleaving order of contexts effectively random: a concurrency bug reproducible today may vanish on the next run. Quota-based scheduling pins the scheduling points to loop back-edges and explicit suspension points, so the same input produces exactly the same interleaving every run — concurrency defects reproduce reliably. For a language aimed at teaching and research, this property matters more than throughput.

A few more scheduling rules: when multiple contexts sleep, they queue by wake time; when `main` blocks and no other context can make progress, the virtual machine reports a deadlock outright instead of hanging; after `main` returns, contexts still blocked in waits are simply discarded.

### Writing concurrency: thread, Mutex, Channel

The `thread` namespace needs no import (`thread` is a reserved package name). `thread.spawn(f)` takes a zero-argument `func<void>` delegate and returns a `Thread` object; `thread.join(t)` blocks the current context until the target thread ends — if the target threw, join re-raises the original exception to the caller, waking every context waiting on that thread. The supporting cast: `thread.yield`, `thread.id` (`main`'s id is 0), and `thread.sleep(ms)`; `sleep(0)` equals an explicit yield.

```
import io;

class Worker {
    public int n;
    public int total;
    public void run() {
        for (int i = 0; i < n; i = i + 1) {
            total = total + i;
        }
    }
}

int main() {
    Worker w = Worker();
    w.n = 1000;
    Thread t = thread.spawn(w.run);
    thread.sleep(5);
    thread.join(t);
    io.print("total: ${w.total}");
    return 0;
}
```

`Mutex` is non-reentrant; waiters queue FIFO, and `tryLock` never blocks. Unlocking a mutex you do not own raises a clear runtime error — not undefined behavior.

`Channel<T>` uses an unbounded buffer: `send` never blocks; `recv` on an empty channel suspends until a value arrives or the channel closes; `close` is idempotent, and takes effect only after draining the remaining buffered values. Once the buffer is drained, receiving a reference-type element yields `null`; value types have no null, and recv then raises a runtime error.

```
import io;

int main() {
    Channel<string> c = {};
    c.send("hello");
    c.close();
    io.print(c.recv());       // hello
    io.print("${c.recv()}");  // null: closed and drained
    return 0;
}
```

The rule that close drains the buffer first is practical: close itself becomes a broadcast stop signal — all receivers stuck in recv wake up together and wrap up, with no extra stop flag needed. It is also the classic use of channels in the CSP model.

### Inside the concurrency primitives

**How suspension happens.**
When interfaces like `sleep`, `join`, `lock`, or `recv` need to block, the virtual machine raises an internal signal; the execution loop catches it, stores the current context's complete call stack, and switches to the next ready context. Instruction position, locals, and exception context all live in the frame stack — this suspension machinery needed no extra instructions in the instruction set. When the blocked logic completes, the wake resumes from the instruction right after the call; the upper layers never notice a switch happened. Java 21's Loom virtual threads likewise move their call stacks onto the heap to mount and unmount them — the same family of ideas.

**Mutex: a lock is fundamentally just a simple data structure.**
NLang's `Mutex` has exactly two fields inside: an owner flag and a wait queue. `lock()` on a free mutex marks the owner; if the mutex is taken (including by the current context itself — that's where non-reentrance comes from), the caller joins the queue and suspends. `unlock()`, when waiters exist, hands the lock directly to the context at the head of the queue and wakes it — hand-off and wake-up in one step, with no window where the lock is free but waiters are still queued.

Unlike locks in other languages — pthread's mutex, std::mutex, JVM's synchronized — which must handle genuine parallel contention across cores with CAS atomic instructions and kernel wait queues, at high cost and complexity, NLang's scheduler runs a single context at a time and switches only at explicit suspension points. Mutual exclusion degenerates into simple bookkeeping: no atomic instructions, no kernel descent. Much like Node.js's single-threaded event loop, the lock here protects not parallel execution but the interleaving of state across suspension points.

**Channel: send hands off directly to a waiting receiver.**
`Channel<T>` is a buffer plus a wait queue. On send, it first checks whether a receiver is already blocked in recv: if so, the value is handed straight to the receiver, bypassing the buffer; otherwise it goes into the buffer. A woken receiver gets the value directly, saving the copy of a push into and pop out of the buffer — Go channels implement the same fast path. close wakes all waiters; the buffered values are consumed first, and only then does recv return null — semantics kept consistent with Go.

**sleep and join.**
`sleep` just writes an expiry time into the timer table. The carrier thread does not doze off at the first sight of sleep: only when no context can make progress does the carrier sleep until the nearest expiry; the timer mostly decides wake ordering. A `Thread` object stores just a number; `join` on an already-finished target returns immediately, and if the target threw, join re-raises the exception as-is. Blocked call stacks stay marked live in the GC, so no matter how long the target blocks, the machinery holds.

### 0.9.x: moving contracts to compile time

0.9.1 through 0.9.9 carried no heavyweight features, but the direction was uniform: catch at compile time what used to surface only at runtime.

**Virtual dispatch checked by signature (0.9.4, 0.9.7).**
Virtual-method and interface dispatch used to match by name alone. In old versions, a subclass could define a same-named method with a different signature, and neither the compiler nor the runtime complained — `f(5)` would misroute to `f(string)`, and the parameter reads would be garbage. From 0.9.4, a signature mismatch is a compile error, and interface-implementation completeness is checked at class definition. 0.9.7 tightened interface members further: interface members are `public` by default — an interface is an outward contract, there are no private members; explicit `private`, `static`, or `const` all fail to compile. The general lesson: whenever dispatch is a by-name lookup, the signature is part of the contract and should be enforced by the compiler.

**Default-argument completion (0.9.6, 0.9.8).**
Constructors and `super()` calls gained default parameters. Default expressions are evaluated at the call site, so constructor defaults cannot touch `this` — the object isn't built yet. 0.9.8 fixed a subtle bug: a default expression containing nested calls allocated temporary argument slots in the caller's frame, but the frame-size calculation didn't account for those temporaries — they would overwrite the outer arguments. Frame size must cover the worst-case temporary-slot depth of the expression — an easy detail for a compiler to miss.

**Cross-module parity (0.9.5).**
Named arguments, function values, and complex default arguments can now cross `.ncu` module boundaries. Default parameters are serialized into the module file as an expression subset, still evaluated at each call site — semantically identical to inlining the source directly. The `.ncu` version moved to 2.3; old modules need recompiling.

**Shift operators (0.9.9).**
`<<` and `>>` now support all integer types. The result type follows the left operand, per the Java/C# rules; `>>` performs arithmetic shift on signed and logical shift on unsigned. A shift outside `[0, width)` raises a clear runtime error — in C this is undefined behavior where different compilers give different answers; NLang pins it down.

**Script runner and embedding entries (0.9.1–0.9.3).**
`nlang script.n` and `nlang -c "..."` run source directly; top-level statements are wrapped into `main()` automatically, the process exit code maps to the top-level return value, no intermediate artifacts needed — usage close to Python. The embedding API gained `runSource`/`runFile`, letting hosts compile and execute dynamic scripts directly; 0.9.3 fixed a memory leak of syntax nodes when one process compiled scripts repeatedly.

### Getting and updating

- Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
- Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

The installers for 0.9.1 through 0.9.9 are on the same releases page.

### Closing

The concurrency model of 0.10.0 is deliberately conservative: a single carrier, deterministic scheduling. What that buys: concurrent programs are as reproducible and debuggable as sequential code. What it costs: no use of multiple cores — for now. Parallelism is the next step, and this deterministic semantics is precisely the foundation that will keep things debuggable after parallelism arrives.
