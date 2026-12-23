---
slug: concurrency-impl-3-channels
title: "Implementing a Concurrent Language (Part 3): Channels"
date: 2026-10-31
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/169618102
  date: 2026-10-31
translated: 2026-12-23
---

In message-passing concurrency models, the channel is responsible for delivering data between execution units and for absorbing the waits caused by mismatched producer and consumer speeds. In actual implementations, the truly troublesome part is usually the latter: what to do with the buffer when the producer runs hot and the consumer cannot keep up; whether a wait should park a virtual thread or block a carrier outright; and once a channel closes, how to guarantee every waiting task is properly woken. Get these details wrong and you get the classic hard-to-reproduce bugs: memory that grows without bound, or tasks stuck forever.

**Reading guide**: this post is written for readers interested in the low-level mechanics of concurrency. You will get the best reading experience if you know the basics of threads, locks, and message passing; unfamiliar terms get short inline explanations, so newcomers can follow the main line too. A glossary sits in the appendix at the end — skip it freely if you have the background.

Go channels have a fast path that is easy to miss: when a send happens to coincide with a waiting receiver, the data is copied directly from the sender's stack to the receiver's stack, bypassing the buffer entirely — which is also why passing a struct does not necessarily trigger a heap allocation. This post dissects the general implementation skeleton of channels, compares the differing approaches of Rust, Erlang, and C#, then walks through NLang's `Channel<T>` internals. M:N and carrier concepts are covered in [Part 1](https://blog.csdn.net/DLite/article/details/169451720); the two-phase parking handshake in [Part 2](https://blog.csdn.net/DLite/article/details/169552814).

Under the hood, mainstream languages' channels are all close cousins: basically one protection lock, one buffer, and two wait queues. Go, NLang, C#, and Rust all share this skeleton; the real differences live in the policy layer — buffering strategy, waiting semantics.

### 1. Go's hchan

The Go runtime's channel structure is called `hchan`; quite a few languages' channel implementations borrow this layout. The structure holds the element type, the capacity, and a send queue `sendq` plus a receive queue `recvq`, all protected by one mutex.

The ring buffer is a key component: at heart an array whose ends wrap, with read and write indices advancing cyclically — no bulk element shuffling. A zero-capacity unbuffered channel allocates none of this. Every `send`/`recv` runs under the lock through one decision tree:

- `recv`: if the buffer has data, take one from the read index and advance it; if empty but `sendq` has a waiting sender, take the value it brought directly; if neither, put the current goroutine into `recvq` and wait.
- `send`: if `recvq` has a waiter, skip the buffer, copy the value straight into the receiver's stack variable, and wake it; if no waiter and the buffer isn't full, write into the ring; if full, join `sendq` and wait.

The send logic contains a **direct handoff** fast path — data passed straight between sender and receiver with no buffer stopover. The value is copied directly from the sender's stack to the receiver's stack, never touching the ring buffer, and never allocating on the heap. This is the key to Go channels passing large structs without creating heap pressure. The handoff done, the receiver is marked runnable — the data transfer and the task wakeup complete in a single round.

### 2. Who sleeps in the wait queue

In an M:N runtime, what gets suspended on a channel wait is a virtual thread or goroutine, not a carrier thread (see [Part 1](https://blog.csdn.net/DLite/article/details/169451720)). A `recv` on an empty channel stores the goroutine's state into a `recvq` node, and the carrier thread goes off to run something else. This is the machine-level reality of the "blocking-straight-line" style from Part 1 — synchronous-looking code whose suspension and yielding happen automatically underneath.

### 3. Dialects of the same structure

The Rust ecosystem has two mpsc (multi-producer single-consumer) channels, one from the standard library (std) and one from the async runtime tokio. The sending side is cloned to share; std's queue is unbounded and `send` returns immediately; tokio's is bounded, and on a full queue `send().await` suspends the task waiting for a free slot. On the receive side, std's `recv()` blocks the OS thread, while tokio's `recv().await` suspends the task. There is no built-in select; multi-way waiting is done by the `select!` macro stitching multiple `recv()`s together. The channel also carries ownership semantics: once a value enters the channel, the borrow checker (part of the Rust compiler) deems the sender unable to touch it — data races are ruled out at compile time.

Erlang / Elixir have no independent channel object: every process carries its own mailbox. send is an O(1) asynchronous delivery — bounded execution time regardless of inbox size, never waiting for the receiver to be ready; the receiving side uses `receive ... after` for pattern matching and timeouts. The process itself plays the channel. Combined with the "processes share no memory" discipline, this mailbox machinery props up an entire telecom-grade fault-tolerant stack.

C#'s `System.Threading.Channels` offers an explicit producer-consumer queue, bounded (fixed buffer capacity) or unbounded (no cap), with the full-buffer policy configurable when bounded (wait, drop-oldest, drop-newest) — aimed at backpressure scenarios. Waiting goes through `await`, placing it in the stackless-coroutine family: same no-thread-taken suspension, but suspension points only at `await` — the coloring constraint from [Part 1](https://blog.csdn.net/DLite/article/details/169451720) applies in full.

JavaScript has no native channels; the community mostly simulates them with Promise queues — async iterators and assorted queue libraries. Under a single-threaded event loop there is no true concurrency, and a channel degenerates into a pure queuing protocol.

For all the surface API differences, every implementation rests on the same two components: a buffer and wait queues. The real distinctions are in sync/async strategy, buffer bounds, ownership model, and how multi-way waiting is done.

### 4. close is a broadcast signal

Channel-closing logic is where business code most easily steps on a rake. Go's convention: only the sender closes. After closing, `recv` first drains the buffer, then returns the zero value (the type's default) together with an ok flag saying "channel closed"; sending on a closed channel triggers a panic outright (Go's runtime-crash mechanism, terminating the program). The runtime does not forbid the receiver from closing — it just means anyone still sending panics on the spot. What close actually does is wake everyone waiting on both queues, giving each the answer "no more data is coming".

### 5. NLang's `Channel<T>`: the same skeleton, different flesh

First, what the user holds. The capacity argument at creation distinguishes the two modes. `Channel<int> a = {};` is an unbounded channel: `send` never suspends, at the price of no backpressure — a producer outrunning a consumer grows the buffer without limit, and memory is the only brake. `Channel<int> b = Channel(8);` is bounded: a full buffer makes `send` queue for a free slot.

Beyond that, three methods. `send(v)` puts a value in; `recv()` takes one out, suspending when the channel is empty; `close()` announces the end of sending, and may be called repeatedly. Post-close behavior is worth memorizing: values already buffered will still be drained by `recv`; after draining, `recv` — and any `send` after close — throws `ChannelClosedException`. It is a catchable exception: wrapping the receive loop in `try`/`catch` makes for a graceful shutdown. The channel is a built-in class — use it directly, no import.

```
Channel<int> ch = Channel(8);
ch.send(42);            // suspends when the buffer is full, waiting for recv to free a slot
int v = ch.recv();      // suspends when the channel is empty, waiting for send or close
ch.close();             // broadcasts "no more data"
```

Landing these lines on the machine, the first question is where the state lives. NLang's channel object is likewise a shell: the instance carries a single hidden handle slot, and the real state lives in the `ChannelSlot` entry of the VM's side table (see [Part 2](https://blog.csdn.net/DLite/article/details/169552814)):

```
ChannelSlot {
    std::deque<int32_t> buffered;      // buffer: type-erased 4-byte heap handles; whatever T is, a handle is stored
    std::deque<ChannelWaiter> waiters; // waiting receivers, each carrying a result pointer
    std::deque<PendingSend> pending;   // senders queued on a full bounded buffer
    bool closed;
    int32_t capacity;                  // 0 = unbounded
}
```

Compared with Go's implementation, NLang makes one different design decision here. What travels through a channel is not the raw value but a 4-byte heap handle — primitives are boxed first (NLang counts string as a primitive: int, float, string and the like are all wrapped as heap objects), and the handle points to the boxed object; class instances and arrays, being reference types, hand over the object handle directly. Direct handoff is therefore always the same `memcpy` — the handle in the sender's frame slot (the variable slot of the current function's frame) is written straight into the result location the waiting receiver registered in advance: 4 bytes, buffer uninvolved. Go avoids boxing by passing values directly; NLang adopts the uniform-handle scheme instead, so the handoff logic only ever moves fixed-size handles and the GC only ever chases handles, oblivious to the concrete type T — at the price of boxing primitives on entry to the channel.

For the waiting and waking logic, NLang reuses directly the two-phase parking handshake protocol from [Part 2](https://blog.csdn.net/DLite/article/details/169552814). The channel merely swaps the protocol's state tags, using `kValue` and `kClosed` to distinguish event types. A receiver that has not yet fallen asleep gets stamped `kValue`; at its recheck it picks up the result itself and runs on — not a single wakeup needed. The pending values in the `pending` queue need no special GC scanning, and this detail saves the root set some work. The root set is the set of starting points the GC scans — from these it discovers all live objects. When a sender parks, its whole call chain moves into the context; the value to be sent stays put in its own function-parameter slot, so scanning from the context covers it — naturally rooted.

On close handling, the broad strokes stay consistent with Go: wake all waiting tasks and tell them no more data is coming. But NLang does something different in how the close signal is delivered. A design invariant always holds on the receive side, guaranteeing the behavior below cannot misfire. Waiters only exist when the buffer is empty (`recv` only sleeps on an empty channel, and a send facing a waiting receiver does a direct handoff — never parking in the buffer first), so every sleeping receiver gets the "closed" answer: those already asleep are woken and throw `ChannelClosedException` at their resume entry; those not yet asleep get the `kClosed` stamp and throw at their own recheck. Any values still in the buffer are drained by subsequent `recv` calls. On the send side, senders stuck in `pending` throw `ChannelClosedException` too: already-asleep senders are woken and throw; not-yet-asleep senders get the close stamp and throw at their recheck — their unsent values are simply never delivered. The exception objects are reused here, to avoid allocating one per waiter. The mechanics: all the sleeping receivers share one `ChannelClosedException` instance, and all the sleeping senders share another — one per camp, handed out to whoever wakes.

Constructing the exception objects happens after releasing the sync-primitive domain lock. The reason is the domain-lock ordering constraint. Constructing a `ChannelClosedException` allocates memory, which requires the container domain lock; and the fixed acquisition order set in [Part 2](https://blog.csdn.net/DLite/article/details/169552814) is containers before sync primitives — holding the sync-primitive lock while reaching for the container lock would be terminated on the spot by the lock-order guard (the runtime mechanism checking lock acquisition order). At wakeup, the exception handle is stored into the woken context, and it is thrown at the resume entry — the program counter still sits at the `recv()` or `send()` call site. From the user's viewpoint, that call threw it itself.

Go marks channel closure via a return value plus an ok flag, but that syntax is not easy to replicate in a strongly typed language. NLang therefore expresses closure with an exception, sparing the return value from carrying double meanings. A bounded channel with a full buffer suspends `send`, which applies natural backpressure to the producer (when consumption lags, the producer is forced to slow with it). The wakeup timing is equally direct: once a `recv` takes a value and frees a slot, the head-of-queue sender in `pending` is woken immediately, value handed straight over. In the pipeline example of [Part 1](https://blog.csdn.net/DLite/article/details/169451720), the consumer exits its loop precisely by catching this exception: close is the "end of stream" broadcast.

### 6. Closing

Taken apart, the channel's underlying parts are not complicated: a buffer, two wait queues, and the direct-handoff fast path.

The interesting part is that by changing only the buffering strategy and the close-signal handling, one and the same skeleton evolves into APIs with very different behavior. Go leans on direct value passing to dodge boxing overhead; NLang chooses the uniform handle model to simplify the handoff — both are weighing implementation complexity against runtime characteristics.

Under virtual threads, channel correctness usually hinges on the wakeup logic. A sloppy close broadcast is a reliable way to breed permanently-stuck tasks — the kind of stealthy bug that is brutal to reproduce.

#### Reading supplement: quick glossary (appendix | not needed for the main line; skip freely if you have the background)

> Only the minimal definitions needed for this post; not a textbook. Dig deeper in the relevant references.

1. **Direct handoff**: the special fast path of channel send/receive — sender and waiting receiver pass data directly, bypassing the buffer.
2. **M:N scheduling**: the model where many virtual threads multiplex a few OS carrier threads; see Part 1.
3. **Two-phase parking handshake**: for virtual-thread waits, distinguishing "registered to wait" from "fully parked asleep", to close the wakeup race window; see Part 2.
4. **Coloring constraint**: the compile-time constraint of stackless coroutines — `await` only inside `async` functions, propagating along the call chain.
5. **Backpressure**: the protection mechanism that blocks the producer when it runs faster than the consumer, preventing unbounded queue growth.
6. **Root set**: the GC's set of scan starting points — all still-referenced objects are found from here.
7. **panic**: Go's runtime crash mechanism; on trigger, the program terminates immediately.

This post reflects NLang 0.11.x and may change later.
Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
