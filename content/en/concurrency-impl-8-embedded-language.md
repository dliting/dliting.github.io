---
slug: concurrency-impl-8-embedded-language
title: "Implementing a Concurrent Language (Part 8): Concurrency and the Embedded Language"
date: 2026-11-06
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170183969
  date: 2026-11-06
translated: 2026-12-24
---

In desktop software whose plugins and interface are written in scripts, the hardest class of fault to track down is a script blocking the host. The symptoms are almost always the same: the window hangs at startup, the process is still there, CPU stays low, and the logs say nothing. It won't reproduce on the development machine, yet it reproduces every single time on the user's side.

Dig deeper and you find it is not C++'s own main loop that is stuck, but a script function. Attach a debugger and you learn that a plugin stopped while calling a function named `host.confirm` during startup. The pause is only the surface. Follow it down and you see that while the script sits stopped, the C++ thread is tied up by it too. Worse, the calls nest: the plugin calls `saveFile`, `saveFile` calls back into the plugin's `onProgress`, and `onProgress` calls `host.log`. Several layers pile up on the call stack, and when something goes wrong it is hard to say which layer is stuck. The situation seems to grow more complicated by the minute and the clock keeps ticking, and in the end you can only ask the user whether to restore the previous project.

What makes this kind of fault draining is not the downtime; it is that afterwards nobody can say which side should fix it.

Cross-language calls have two directions. [Part 7](https://blog.csdn.net/DLite/article/details/170124784) covered NLang calling C++ native code; this post covers C++ native code calling NLang. The latter is also called script embedding. Unlike launching a separate process to run a script, an embedded script and the host program (C++, say) run in the same process space.

The word "host" does not denote the same party in the two posts. In this post, the host is the C++ side; in the previous post's native-call context, it was NLang's interpreter.

With the call direction reversed, the questions that matter change too: whose thread is it, does a callback count as blocking, where does output go, can a reverse call stop and wait. Lua, V8, CPython, and JNI have all run into these questions, and their answers differ.

## 1. Putting the Script in the Process: What It Saves and What It Costs

Putting the script inside the process saves the handover cost of crossing a process boundary, and takes on the risk of a shared address space. The subprocess approach isolates thoroughly: a script crash does not drag the host down, and the two sides keep their own languages, versions, and crash handling; the price is that data must be serialized before it can cross the boundary, every call pays a round-trip delay, and debugging has to reach across two boundaries.

Embedding skips all of that, at the cost that one wild pointer or one infinite loop in a script can strike the host directly. Both ledgers come down to the same sentence: whoever owns the process is on the hook for every cross-boundary agreement.

A minimal embedding looks like this:

```
#include "nlang/embed/NLang.h"

int main() {
    nlang::initialize();
    nlang::Interpreter itp;
    itp.load("app.ncu");
    return itp.run();
}
```

One `Interpreter` maps to one program: pick one of `load`, `runSource`, or `runFile`, `run` at most once — it returns the exit code of the script's `main` — and `call` as many times as you like. One choice is worth making up front: to run a second script, do you build another instance or reuse this one? My practice is to build another; two instances share no state between them, so there is no guessing how two programs might affect each other.

`load` takes a compiled `.ncu`. To run source directly, use `runSource`: it compiles internally and then executes, and the top-level `return` value becomes the exit code.

## 2. One Interpreter Instance, One Thread

In most languages, an interpreter instance has exactly one thread running behind it.

The Lua manual spells it out: the `thread` type means a coroutine, nothing to do with OS threads; the library itself is reentrant and holds no global variables, but it offers no multi-thread synchronization mechanism either. If two threads share one state, serialization is up to the callers themselves. The common practice is to open one state per thread.

V8's `Isolate` works the same way. The documentation says it may be entered by at most one thread at any instant; another thread that wants in must first synchronize through `v8::Locker`.

JNI is more absolute: `JNIEnv` is valid only on the current thread. A native thread that wants to call Java must first attach with `AttachCurrentThread`, and detach with `DetachCurrentThread` when done.

Their reason is the same one: an interpreter instance's state is in constant motion — the evaluation stack, the instruction pointer, the collection bookkeeping, the current exception — all of it changes with execution. This state can only be touched by one thread. Let two threads share one instance and they share one whole set of mutable state; what locking costs depends on how often the two sides contend, and once contention gets heavy, the time parallelism saved gets handed right back.

For NLang, the simple case runs embedded scripts through `Interpreter`. One `Interpreter` instance has a single thread behind it. The tasks that run concurrently inside a script — those started by `thread.spawn`, those waiting on channels — all line up on that thread: when one suspends, the next steps up, and only one is interpreting bytecode at any instant.

On this single thread, the script's internal concurrency works as usual: tasks started by `thread.spawn`, channels, and `Future/Promise` all take turns on this one thread, with no cross-thread sharing involved (the scheduling is covered in [Part 1](https://blog.csdn.net/DLite/article/details/169451720)). Functions registered by the host are serialized for the same reason — only one runs at a time, so you never have to worry about the script mutating an object halfway through your own execution.

But NLang does not stop there: it also supports multi-threaded concurrency for embedded scripts, which makes it more powerful than script languages limited to a single embedding thread. For a host to give its scripts multi-threading, it has to go below `Interpreter`, down to NLang's `VmExecutor` layer, and call `SetCarrierThreadCount(n)` before `Execute`. NLang's `Interpreter` can be seen as a thin wrapper over `VmExecutor`, supporting only single-carrier embedding.

## 3. Handing C++ Functions to the Script: No Library, No ABI

A script can use only what the script runtime hands it. To get at a value that only the C++ host knows, C++ must pass it in through a registered function.

That takes one half from each side. C++ calls `registerHostFunction` with a name and a piece of code, and the script runtime records it in a table; the script declares a function of the same name, the two sides line up, and a call lands on that code.

The whole Native Call machinery is useless here. In that direction the initiator is NLang: the C++ code lies in a separate dynamic library, exporting symbols per an ABI, and the loader still has to verify versions first. Here the initiator is C++; NLang is installed inside its process, and what gets registered is an ordinary piece of C++ code — no library to load, no ABI to check, no use for version probes. For example, suppose the script wants to know "how long has it been since the last save". In the script:

```
import io;
native long msSinceSave();
int main() {
    long elapsed = msSinceSave();
    io.print("${elapsed} ms since the last save");
    return 0;
}
```

On the C++ side, the registration looks like this:

```
#include <chrono>
#include <cstdint>
#include "nlang/embed/NLang.h"

nlang::Interpreter itp;
static const auto savedAt = std::chrono::steady_clock::now();

itp.registerHostFunction("host", "msSinceSave",
    [](const std::vector<nlang::Value>&) {
        auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now() - savedAt).count();
        return nlang::Value(int32_t(ms));
    });
```

A registered function is called only when the script reaches that line, and at that moment the script stands right there. The script runtime always treats it as blocking; that protocol is detailed in [Part 7](https://blog.csdn.net/DLite/article/details/170124784).

Treating it as blocking costs something: however long this C++ runs is how long the script call waits, and other tasks on the same instance stand still for that stretch. What comes back is one firm rule: for code the host writes, the script runtime cannot see how long it will run — rather than guess, it treats every call as a rendezvous wait.

Treating every callback as a rendezvous wait has counterparts in other languages too. However long a Lua C function runs inside `lua_pcall`, the caller waits that long; meanwhile no other thread can enter that state; Python's `PyObject_Call` holds the GIL, so no other thread gets in.

In NLang, exceptions cross this call boundary in both directions. A C++ exception thrown by a callback becomes a `catch`able `Exception` on the script side; an exception thrown by the script keeps its original instance as it passes out through the callback, so the host receives the very same object. This is handy when writing a plugin system: an exception thrown by a plugin can be relayed to the user verbatim, with no need to construct a new one.

## 4. The Script's Output and Input

Output and input have no bearing on concurrency correctness, yet leave them out and integration with a logging panel or a command line jams up immediately. What they decide is a different matter: who decides what the script gets to see.

A script's `print` does not reach the host's log panel; its default target is the process's standard output. To send `print` into the host's logging system, registering two callbacks is enough:

```
#include <cstdio>
#include "nlang/embed/NLang.h"

nlang::Interpreter itp;

itp.setOutputHandler(
    [](const char* text) { std::printf("[nlang] %s", text); },
    [](const char* text) { std::fprintf(stderr, "[nlang-err] %s", text); });
```

Taking over output is something other runtimes do too; the difference is the scope you can manage. Python swaps out `sys.stdout` to steer `print` elsewhere; Lua's `print` is a C function in the standard library, so registering one of the same name replaces it; Node's `console` is a global object and can simply be overridden. Swapping at that level affects every script in the whole process; NLang makes it an instance-level registered callback, so two `Interpreter`s can each set their own.

For a script to read from something else — say, input taken from the host's log panel — the host registers a function, and the host arranges where to read and how. Where output goes and where input is read from: the host settles both.

## 5. Calling the Script from C++, and When It Can Stop

The host has two ways to call into an NLang script.

One is `call`, which invokes a script function once the script is running: when the host wants to call an NLang function, it goes through `call <module name>.<function name>`.

Once `call` enters the script, control is handed over — and mid-execution, the script may turn around and use the VM again. Printing an object, for instance, triggers `toString`, which is tantamount to dispatching a new call into the VM in the middle of the script function's execution. The two layers nest into a ring: the VM waits for the user method to return while the user method is itself using the VM. [Part 6](https://blog.csdn.net/DLite/article/details/169937936) calls this window reentrant evaluation, and covers why it can still stop: the stack was moved onto the heap in the first place.

Stopping in the middle means every stack frame in the ring must freeze at once. Again it leans on the stack living on the heap: just move a pointer, like rolling up a spread-out blueprint — the blueprint needs no redrawing, only a mark changes. Once frozen, the carrier goes off to run other tasks, and when the result comes back, execution picks up right where it left off. Earlier, waiting points inside this window were rejected outright — even `sleep` was not allowed inside `toString`; that has now been opened up.

The other way is `run`: the host loads source through `runSource` or `runFile`, which compiles and runs it automatically. Script calls made through `run` can support multiple carriers, and thereby multi-threaded concurrency.

On top of that, the two ways, `run` and `call`, can also be combined.

If a script function is called via `call` outside a `run` execution window, parking is rejected across the board. Parking means a context yielding up its carrier; see [Part 1](https://blog.csdn.net/DLite/article/details/169451720) for the full explanation. In this situation no carrier is running, so the moment something parks, nobody takes over. A context left suspended with no one to wake it ruins the instance, and the host's only recourse is to restart the process. The rejection looks strict, but it is the only policy that leaves no opening for that consequence.

NLang therefore rules: outside a `run` execution window, any call that would stop the script is rejected. When that happens, it throws a catchable runtime error saying "no carrier is running in this call window — stop here and nobody will take over". Rejected cases include `thread.yield`, `thread.sleep`, an unfinished `Future.get`, a contended lock, an empty channel, a full buffer, and so on. `thread.spawn` is rejected too, and the message names `spawn`: the new task has no carrier available to run it.

A `call` triggered during a running `run` is not bound by this rule. In that case a carrier is running, parking works as usual, and contexts on other threads keep going.

The difference between the two call windows above is only whether a carrier is running. Park with a carrier present, and yielding it still leaves someone to take over; park with no carrier, and you get an endless wait with nothing to wait on. So to call a script function via `call` outside `run`, either guarantee that it never suspends, or move the concurrent flow inside `run`.

Other languages let the host call into scripts too, and mostly do it synchronously and blocking. Lua fetches the function with `lua_getglobal` and then runs `lua_pcall`, and the state stays held by the caller for the whole call; Python's `PyObject_Call`, JNI's `CallStaticIntMethod` family, and Node-API's `napi_call_function` work the same one-question-one-answer way — whatever the script waits for, the calling thread waits for.

By comparison, NLang abstracts one more layer, splitting the window by whether a carrier is running: during `run` the script may park in the middle of a call, and outside `run` parking is always rejected. This layer is not superfluous — it concedes that sometimes the host thread is the scheduler thread, and sometimes it is not.

Taken together with the native-call machinery from the previous post (script calls host) and the script embedding discussed here (host calls script), the two parallel mechanisms differ as follows:

|  | Script calls host | Host calls script |
| --- | --- | --- |
| Initiator | bytecode | C++ |
| Is a carrier running | yes | yes during `run`, no outside `run` |
| Can it park | no — the callback occupies the carrier while it executes | yes during `run`, rejected outside `run` |
| Who bears the cost of waiting | one carrier | the host's own thread |

## 6. After Multiple Carriers, the Responsibility Lands on the C++ Side

For NLang as an embedded script, once the carrier count is turned up, the cross-boundary responsibilities have to be redrawn. Locks inside the script still belong to the VM; state shared between host and script plays by new rules.

Once carriers multiply, callbacks into host native functions are no longer serialized: one may run at the same time as bytecode on another carrier, or at the same time as another callback. A cache, a file handle, a piece of interface state — as soon as both sides touch it, the host must synchronize it itself. The consequence of not synchronizing is not an immediate crash; it is two sides changing the same state at once, with the error surfacing far from its cause — the most time-consuming kind of bug to chase. That is not the script VM's responsibility: only the host knows which resources are shared, and the VM sees only the objects inside the script.

An even easier mistake than sharing state is handing the same interpreter instance to two threads at once. An instance is not a concurrency primitive, for the same reason as Lua's state. One `Interpreter` is driven by one host thread at a time; two threads calling the same instance concurrently is misuse. Reentrancy protection is a check against exactly this misuse; it does no concurrency control. For concurrency, use one instance per thread, each running its own program.

There is one more cost not written into the code: debugging after embedding requires someone who can read both the VM's stack and the host's call stack at the same time. That cost usually falls on whoever maintains the software, not on whoever wrote the first version.

## Closing

Once a script is embedded, two concurrency models run side by side in the process. One lives in the bytecode (more complicated still once JIT is in the picture) and is the scheduler's to command; the other lives in C++ and is the host's to command. This is not a performance trade-off — it is two schedulers bound into one process, and if either side's assumptions break, the other side breaks with them. The agreements at the seam come down to a handful: host functions are always treated as blocking; callbacks into native functions must be short and must not throw exceptions; a window with no carrier running must not park; one interpreter instance is driven by one host thread.

The script VM guarantees the script's own concurrency semantics; the C++ host guarantees the shared state across the boundary. With that line drawn clearly, when a plugin crashes you can split the stack by layer into which layers are C++ and which are script; when the host hangs, you no longer have to suspect that a script changed something it was never given leave to change.

## References

- [Implementing a Concurrent Language (Part 1): Choosing a Concurrency Model](https://blog.csdn.net/DLite/article/details/169451720)[https://blog.csdn.net/DLite/article/details/169451720](https://blog.csdn.net/DLite/article/details/169451720)
- [Implementing a Concurrent Language (Part 2): Locks and Atomic Operations](https://blog.csdn.net/DLite/article/details/169552814)[https://blog.csdn.net/DLite/article/details/169552814](https://blog.csdn.net/DLite/article/details/169552814)
- [Implementing a Concurrent Language (Part 3): Channels](https://blog.csdn.net/DLite/article/details/169618102)[https://blog.csdn.net/DLite/article/details/169618102](https://blog.csdn.net/DLite/article/details/169618102)
- [Implementing a Concurrent Language (Part 4): Future/Promise and Multi-way Waiting](https://blog.csdn.net/DLite/article/details/169735225)[https://blog.csdn.net/DLite/article/details/169735225](https://blog.csdn.net/DLite/article/details/169735225)
- [Implementing a Concurrent Language (Part 5): Timers and the Scheduler](https://blog.csdn.net/DLite/article/details/169837599)[https://blog.csdn.net/DLite/article/details/169837599](https://blog.csdn.net/DLite/article/details/169837599)
- [Implementing a Concurrent Language (Part 6): Garbage Collection and Multiple Cores](https://blog.csdn.net/DLite/article/details/169937936)[https://blog.csdn.net/DLite/article/details/169937936](https://blog.csdn.net/DLite/article/details/169937936)
- [Implementing a Concurrent Language (Part 7): Concurrency and Native Calls](https://blog.csdn.net/DLite/article/details/170124784)[https://blog.csdn.net/DLite/article/details/170124784](https://blog.csdn.net/DLite/article/details/170124784)

## Appendix: Glossary

If you run into an unfamiliar term, check here first; skipping it does not affect the main line.

1. **Embedded language**: fitting the script runtime into the host process and using an API to load, execute, and call scripts — the counterpart to the subprocess approach.
2. **Reentrant evaluation**: the execution window formed when the VM calls back into user code mid-operation, for example a `toString` override or a host callback.
3. **Host**: the side that owns the process and the main loop. In native calls this means NLang's script runtime; in embedding it means the C++ program.

Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
