---
slug: concurrency-impl-1-choosing-a-model
title: "Implementing a Concurrent Language (Part 1): Choosing a Concurrency Model"
date: 2026-10-29
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/169451720
  date: 2026-10-29
translated: 2026-12-23
---

Anyone who writes interpreters or builds virtual machines eventually hits the same hard problem: when a function blocks mid-flight waiting for something, where does its execution state live?

The everyday phenomena everyone knows — Go spinning up a million goroutines at the drop of a hat, one blocking `requests.get` in Python dragging the whole event loop to a halt, C#'s `async` infecting every layer it touches — all trace back to this one question.

For a language to support concurrency, the first question to answer is: where does a suspended execution context live — in a kernel stack, on a user stack, or in a state machine generated at compile time? This post first lays out the possible thread-model ratios, then walks through how the mainstream solutions — Go, Java, C#, Rust, Python, Node — handle the "suspended context" at the machine level, and finally explains NLang's own choice: it moves the call stack off the C++ stack onto the heap, restructuring the recursive interpreter into a frame-stack machine. The concrete primitives — locks, channels, Futures — are left for later posts in this series.

### 1. Suspending a function: what the machine actually has to save

Two pieces of groundwork first. Program memory divides roughly into stack and heap: the **stack** is the call stack — every function call pushes a frame automatically, and the frame pops on return, its lifetime bound to the function; the **heap** is dynamically allocated memory whose lifetime is not tied to any single function — in C++ the developer manages it by hand, managed languages leave it to the garbage collector (GC). The recurring phrase "moving the call stack onto the heap" means exactly this: turning stack frames that would auto-destruct on function return into ordinary heap data that can be stored freely and collected normally by the GC.

The other key piece is registers — the CPU's high-speed storage cells. Two matter here: the program counter PC, recording the address of the next instruction to execute, and the stack pointer SP, marking the current top of the stack.

An ordinary function call is clear at the machine level: on call, the CPU pushes a frame holding locals and the return address, and the PC jumps into the function; on return, the frame pops and the PC switches back to the call site. The whole call chain is a linked sequence of frames on the stack, with SP pointing at the topmost:

```
main()             ← frame: locals + saved return address
 └─ f()            ← frame
    └─ g()         ← frame; SP points here, PC is executing an instruction inside g
```

To suspend a function mid-execution, only three things need saving: the PC instruction position, the SP stack-top position, and a handful of in-use registers. The whole call chain and each level's locals can stay untouched. This operation — suspending an execution flow mid-stream and later resuming it in place — is what this series calls parking.

Every coroutine implementation stores these three pieces of state; the differences lie only in the storage scheme. On top of that come two independent design choices: whether a coroutine carries its own full stack (stackful vs stackless), and whether scheduling switches happen when code yields voluntarily (cooperative) or when the runtime interrupts at will (preemptive).

The switching costs are typical 2026 desktop numbers: an OS thread switch must trap into the kernel, save and restore registers, and run through the kernel scheduler — microsecond-scale overhead. A pure user-mode coroutine keeps its state and registers in user-mode memory; a switch is just a few move instructions, well under a hundred nanoseconds. When people say coroutines are "light", the real reason is that the switch happens in user mode — no kernel descent.

### 2. Thread-model taxonomy: 1:1, N:1, M:N

Where the suspended state lives answers "can the state be moved?". There is also an orthogonal question: in what ratio do the language-level execution flows map to kernel scheduling entities. That mapping directly determines the concurrency ceiling and how blocking propagates, and it sorts thread models into three classes.

**1:1: one language thread per kernel thread.** Traditional multithreaded programs strain at a few thousand threads, and the reason is the mapping itself: each language execution flow maps to an OS thread, so creation and switching both trap into the kernel, and every kernel thread occupies real kernel resources — a few thousand, maybe ten thousand, is roughly the ceiling. The folk wisdom that "threads are expensive" comes from the 1:1 model. The benefits come from the kernel too: any thread blocked inside a system call drags no one else down, and multiple cores are usable naturally. Python `threading`, C++ `std::thread`, and Java threads before virtual threads all belong here.

**N:1: all execution flows crowd onto one kernel thread.** The two classic pains: one execution flow enters a blocking system call, and the whole process stalls; and with a single kernel thread, multiple cores sit idle. What you get in exchange is that all switching stays in user mode — dirt cheap. The event loop is the modern shape of N:1: Node and asyncio dodge the first pain with the discipline of "all-non-blocking IO, never block the loop", and dodge the second by running multiple processes.

**M:N: language-level execution flows multiplex a small pool of kernel threads.** Go's million-goroutine casualness and Loom's million virtual threads are both products of this category: execution flows are cheap to create and cheap to switch, and multiple cores do real parallel work — the benefits of both sides. The cost is that the runtime must ship its own scheduler, and for a scheduler to intervene, the precondition is that the mid-execution state can be moved away wholesale — which brings us back to the three things from section 1. How to move them is what the next two sections split on: the stackful route moves the whole stack; the stackless route leaves no stack at all.

This dividing line also explains the carrier-pinning problem that recurs below. The carrier is the kernel thread that hosts a virtual thread: in 1:1 the scheduling authority is in the kernel, and any block has the kernel to fall back on; in M:N the scheduling authority is in the user-mode runtime, and the runtime must see every suspension — the one it cannot see (a native call, an un-instrumented block) pins the virtual thread together with its carrier, and no migration happens. Loom's `synchronized`, Go's cgo, and NLang's FFI are three versions of the same gap.

### 3. The stackful route: a switch is just swapping a stack pointer

The most primitive stackful coroutine is the fiber: Windows Fiber, POSIX `ucontext`, Boost.Fiber all belong here. Each execution flow gets a contiguous fixed-length stretch of stack memory; to switch, save the current SP, PC, and registers, load the new flow's state into the CPU, and the switch is done. The benefit is intuitive: the whole call chain survives intact, and a function at any depth can suspend at any time.

The cost comes from the same contiguous bare-stack design: the stack has a fixed length and cannot over-provision; the GC cannot make sense of this stack memory — it cannot tell which words are pointers; after suspension it is hard to walk the call stack portably; and canceling a suspended fiber from outside is messy — C++ objects living on that stack must be resumed to their proper frames before their destructors can run.

**Go's stackful coroutine has three core mechanisms worth studying.**

**Stacks relocate.** A goroutine's initial stack is only about 8 KB; when it nears capacity, the runtime allocates a bigger one (doubling small stacks, tapering the growth of large ones), copies the old contents over, and fixes up every pointer into the old stack — any code that took a local's address `&x` must have that pointer rewritten at relocation time. This demands that the compiler generate an exact type map of the stack layout, marking which slots hold pointers.

**Blocking calls are rewritten as suspensions.** The core is the netpoller: when `conn.Read()` has no data, the goroutine does not sit inside a blocking system call. The runtime registers the file descriptor with epoll (Linux) / kqueue (FreeBSD) / IOCP (Windows), stashes the goroutine's state into the scheduling structure and onto a wait queue, and the scheduler goes off to run other goroutines. When data is ready, the poller marks it runnable again. This is the classic answer to the C10K problem — a million connections that look like they're blocking in reads need only a handful of OS threads underneath.

**Preemption iterated.** Early Go checked the preemption flag only at function entry, so a tight loop with no function calls starved the scheduler outright. Go 1.14 introduced asynchronous signal preemption: a runtime monitor thread signals the goroutine to stop it at a safepoint — a position where the runtime can pause safely with consistent state. The scheduling architecture is the classic GMP: G is the task, M the kernel carrier thread, P the logical processor with its local queue; when an M blocks, the P can detach and attach to another M to keep running tasks, and Ps steal work from each other for load balancing.

**Java's virtual threads (Project Loom) go further: the stack is no longer one contiguous block.** A virtual thread's call stack is split into independent stack chunks that all live on the Java heap, managed by the GC. While mounted on a carrier thread, the chunks expand into a real stack; at a blocking point — `LockSupport.park`, socket IO — the chunks freeze back onto the heap, and the carrier thread goes off to run other virtual threads. That is also why creating a million virtual threads is easy and does not exhaust OS thread resources — the sleeping ones are just a pile of heap data. The costs are the copy overhead of freezing and thawing, plus two classic limitations: `synchronized` blocks and native JNI frames cannot be frozen and pin the carrier with them — JDK 21 still has this problem, with later versions improving it continuously. JEP 444 (JDK Enhancement Proposal) also explicitly declines time-slice preemption: yielding depends entirely on blocking points.

**Erlang BEAM is the venerable count-the-steps preemption scheme.** Its processes are preemptible stackful coroutines; each process carries a small private heap, communicating by message passing with no shared memory by default. Scheduling counts reductions — bytecode execution steps — one per function or BIF call, and when the quota fills up the process is forced to yield; since OTP 19.2 the quota is 4000 reductions. No signals, no interrupts — just counting at the interpreter loop's safepoints. This design, straight out of the telephone-switching era, has never changed its approach, and it is still simple.

### 4. The stackless route: the compiler splits a function into a state machine

A stackless coroutine has no independent call stack. Suspension comes from a compile-time transformation: at every `await` position, the function is sliced into segments and becomes an explicit state machine; locals that live across suspension points are promoted into fields of the state-machine object. C#'s `async` is the easiest example to read:

```
// compiler-generated state machine (illustrative)
struct FetchStateMachine {
    int state;                     // 0 = start, 1 = after the first await
    int len;                       // a local surviving the await, promoted to a field
    int result;                    // the value handed back to the caller on completion
    Task<int>.Awaiter awaiter;
    void MoveNext() {
        switch (state) {
        case 0:
            awaiter = CountAsync().GetAwaiter();
            if (!awaiter.IsCompleted) {
                state = 1;
                return;            // "suspend" = an ordinary return
            }
            goto resume;
        case 1: resume:
            len = awaiter.GetResult();
            result = len + 1;
            state = -1;            // done
        }
    }
}
```

"Suspending" is just an ordinary return; resuming is the scheduler calling `MoveNext()` again. The abstraction of "mid-execution" collapses into a heap object holding a state tag and a few fields. Herein lies both the source of stackless coroutines' fast switching and low memory — and of every one of their limits, all of which trace back to this transformation.

This compile-time transformation brings a practical constraint, the well-known **function coloring problem**: `await` may appear only inside `async` functions, and the callers of an `async` function must in turn handle the asynchronous result and become `async` themselves — the constraint propagates up the call chain layer by layer. This is not designer taste; it is the necessary consequence of the compile-time rewriting. C#, Rust, and Python async are all bound by it.

The second limit: the suspension points can only be where the compiler recognizes an `await`. The semantics of expression temporaries, destructors, and `finally` along the two distinct paths — normal return versus suspension-and-resume — must each be handled separately by the compiler, which is exactly where async-compiler bugs cluster.

Rust's async is the stackless, zero-cost version: an `async` block generates a state machine implementing `Future::poll(cx)`; an executor (Tokio) polls it forward repeatedly; on suspension a `Waker` callback is saved, to be re-triggered when ready. The state machine itself can live on the stack with no vtable overhead (it gets boxed when spawned onto a multi-threaded executor); the costs are that there is no preemption — long computations must yield voluntarily — and that the state machine is self-referential, requiring the `Pin` machinery for safety.

Python `asyncio` is another instance of the same mechanism. `yield` is natively a hand-written suspension point: CPython's generator frames already live on the heap; `yield` saves state and returns, `send()` resumes; `async/await` is only a syntactic wrapper. The event loop polls an IO multiplexer on a single thread and advances coroutines once IO is ready. The Python pitfall from the opening now explains itself: a single-threaded event loop has no preemption, so one blocking synchronous call freezes the whole loop.

A side note: **interpreters are naturally suited to the heap-frame route.** Their call stack is a program-side data structure to begin with. Lua coroutines keep their call information on the heap per `lua_State`, at near-zero creation cost; CPython 3.11 also moved frame objects onto the heap. This conclusion gets used later.

There is one more model that often gets mixed in: event loop + non-blocking IO — the N:1 route from section 2's taxonomy; that is precisely it. Python asyncio, Node.js, and Nginx all belong here. It doesn't even have the concept of "suspending a function": file descriptors are set non-blocking, a read with no data returns immediately, a watcher is registered with the multiplexer, and the event loop blocks waiting for events; on readiness, the registered callback runs. Function logic is torn into a before-registration half and an after-callback half — the origin of callback hell; `await` is the syntactic sugar that flattens the nesting.

Summing the four routes up side by side (switching costs again being typical 2026 desktop numbers):

| Dimension | 1:1 kernel thread | Stackful coroutine | Stackless coroutine | Event-loop callbacks |
| --- | --- | --- | --- | --- |
| Multiplexing ratio | 1:1 | M:N | M:N | N:1 |
| Stack | kernel-managed, MB-scale | full private stack per coroutine | none; a state-machine object | no suspended stack |
| Where it can suspend | any blocking call | any call depth | only at `await` markers | manual before/after splitting |
| Function coloring | none | none | present | present (callback boundary) |
| Preemption | kernel preemption | safepoint/signal preemption | usually unsupported | none |
| Switching cost | microseconds (kernel trap) | ~100 ns | nanoseconds (a return) | the overhead of a function callback |
| Representative implementations | Python threading | Go, Loom, BEAM | C#, Rust async | Node, asyncio, Nginx |

### 5. NLang's choice: why, in the end, there is no await

The frame-stack machine is what finally shipped, but the selection process itself is more instructive: what gets rejected often reveals more about the design thinking than what gets adopted. In the research phase, the initial leaning was toward the Java route: virtual threads plus async stackless coroutines coexisting, bridged by Futures. What landed instead was a single mechanism, with the `await` keyword explicitly dropped. Four core judgments:

**Rejecting the fiber route.** A fixed contiguous stack either wastes memory sized to the peak, or requires Go-style stack relocation plus pointer fixup; a million tasks at 64 KB each already costs tens of gigabytes. More decisively, NLang's frames already live on the heap, keeping only the active frames — memory cost close to a stackless state machine. The fiber's downsides — GC blind spots, non-portable stack walks, external cancellation, exception-handling headaches — are all avoided, while its benefits overlap with what we already have.

**Rejecting the compile-time state machine.** The state machine saves memory on the premise that frames are large and that few locals survive across suspension points. NLang's frames are all uniform 8-byte slots, already tiny — the memory gap is erased. But the costs are fully present: suspension can trigger anywhere (`sleep`, `recv`, IO can appear at any call depth), and the state-machine rewriting, temporaries across suspension points, and dual-path `finally` semantics are all still owed — without any order-of-magnitude performance gain to show for it.

**Rejecting the `await` keyword, for two reasons.** First, model membership: NLang chose the blocking-virtual-thread route, the same family as Go, Loom, and BEAM — none of them have await. `await f` and `f.get()` are semantically equivalent; a new keyword would only mislead users into thinking a second async system exists. Second, grammar cost: early syntax-prototype testing already showed quite a few shift-reduce conflicts in the baseline grammar; adding await would greatly multiply them, and papering over the conflicts with precedence rules is just sugar — not worth the parser complexity.

**Rejecting signal preemption.** Go's signal-based preemption is designed for compiled native code, which has no natural safepoints. A bytecode interpreter carries safepoints natively: function entries and loop back-edges (the jump that hops back to the loop head at the end of each iteration). Counting quota at the back-edges is precisely BEAM's reduction-counting idea — no signals, no interrupts.

The core conclusion: a bytecode interpretation loop is itself a state machine; a recursive interpreter merely hides the call stack on the C++ stack. Moving the call stack onto the heap — Lua, CPython's heap frames, Loom's stack chunks — is one and the same direction. Thus the architecture settled: a unified frame-stack substrate. Virtual threads = heap-frame contexts + quota-based preemptive scheduling; coroutine capability emerges naturally from blocking calls that park. Against section 2's taxonomy, this is M:N — and NLang does not issue a separate "coroutine" concept: M:N multiplexing itself is the coroutine effect, and every function is natively suspendable. The isolation rules, duplicate synchronization primitives, and cross-model deadlock risks that the dual model would have carried all vanish with the single model.

### 6. The language surface: blocking-straight-line code, no coloring

The user-facing API shows no async markers:

```
import thread;
import io;

class Producer {
    public Channel<int> feed;
    public void run() {
        for (int i = 1; i <= 10; i = i + 1) {
            feed.send(i);
        }
        feed.close();
    }
}

int main() {
    Producer p = Producer();
    Channel<int> c = {};
    p.feed = c;
    Thread producer = thread.spawn(p.run);
    int sum = 0;
    while (true) {
        try {
            sum = sum + c.recv();     // parks on the empty channel, no carrier occupied
        } catch (ChannelClosedException e) {
            break;                    // close doubles as the broadcast stop signal
        }
    }
    thread.join(producer);
    io.print("consumer: summed 1..10 to ${sum}");
    return 0;
}
```

`thread.spawn` dispatches on the passed function's return type: `func<void>` produces a `Thread`, `func<T>` produces a `Future<T>`; `get()` is a blocking fetch — it parks the current virtual thread, continues when ready, wakes all waiters together, and re-raises exceptions as-is. Under the hood a Future is "state + waiter list"; its internal structure is covered in a later post. `Mutex`, `ReentrantMutex`, `Semaphore`, and `AtomicInt` are built-in primitives; tools like `WaitGroup` are implemented in the standard library's `concurrent` package on top of the base primitives, without touching the VM core.

This model naturally covers the single-threaded async scenario: by default a single carrier, with multiple tasks taking turns on timers, channels, and joins — the same problem space as the JS event loop, just written as sequential blocking code, no callbacks.

| JavaScript | NLang |
| --- | --- |
| event loop | scheduler run queue (single carrier by default) |
| `setTimeout(f, 100)` | `thread.spawn(f)` + `thread.sleep(100)` |
| `await promise` / `Promise.all` | `f.get()` / `thread.join(t)` |
| callback nesting | write it sequentially |

### Closing

NLang's choice follows the interpreter's own shape: once frames live on the heap, virtual threads and coroutines merge into one concept, suspension is just moving frames, preemption is a quota check, and `await` becomes unnecessary sugar. The blocking-straight-line development experience, reproducible scheduling under a single carrier, and zero extra thread burden on the embedding side all fall out of this mechanism for free.

Plenty of concurrency problems trace back to how the execution state is stored and migrated. Different implementations bring their own constraints; systems with similar underlying mechanisms tend to hit the same class of problems.

This post reflects NLang 0.11.x and may change later.

Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
