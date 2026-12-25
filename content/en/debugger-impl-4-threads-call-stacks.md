---
slug: debugger-impl-4-threads-call-stacks
title: "Implementing a Debugger (Part 4): Threads and Call Stacks in Concurrent Debugging"
date: 2026-12-22
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172875716
  date: 2026-12-22
translated: 2026-12-24
---

Two threads stop in the same function — why does the debugger show a different call path once you switch between them?

This post looks at how a debugger reconstructs call stacks in a concurrent program. It starts with C++ code and x64 assembly to show how a debugger finds the caller from a return address, then uses the NLang virtual machine as an example to explain where the debugger looks for a task's stack frames after the task parks or changes carriers. It closes with two debugging experiments that show how to combine the call stack with scheduling state to tell whether a task is still waiting.

## 1. A Thread's Execution State

The C++ program below uses two threads, one to parse a file and one to copy it. Both use `readBlock` to read data into their own buffer.

```cpp
void parse() {
    readBlock();
    decode();
}

void copyFile() {
    readBlock();
    writeBlock();
}

void start() {
    std::thread parser(parse);
    std::thread copier(copyFile);
    parser.join();
    copier.join();
}
```

Suppose that when the program pauses, both threads happen to be inside `readBlock`. In GDB, `thread apply all bt` prints the call stack of every thread. For easy comparison, the first two backtrace lines of the two threads are listed side by side below.

```text
Thread 2             Thread 3
#0  readBlock()      #0  readBlock()
#1  parse()          #1  copyFile()
```

Each line stands for one function call that has not returned yet. Frame `#0` is `readBlock` in both threads; the difference only appears at `#1`. Thread 2 called `readBlock` from `parse`, while thread 3 called it from `copyFile`. The debugger tells the two calls apart through the return address each one saved on its own stack.

Threads in the same process can run the same machine code, but every native thread has its own stack. On a function call, the program saves the return address on the stack, and often local variables and some register values as well. The space one function call occupies on the stack is called a **stack frame**. When the function returns, the program releases that frame and carries on with the caller's code.

To find the current call, start with two registers of the x86-64 processor. The instruction pointer `RIP` tells the debugger which instruction the thread stopped on, and the stack pointer `RSP` gives the address of the current top of the stack. In the example above, the two threads' `RIP` values can be identical while their `RSP` values point into their own stacks.

When the OS switches the processor from one thread to another, it saves the register state the original thread needs in order to resume. The data on the stack stays in memory — normally no whole-stack copy is involved. When the original thread runs again, registers such as `RSP` are restored and the thread keeps using its original stack.

Under GDB's default all-stop mode, when one thread hits a breakpoint the other threads pause too. Use `info threads` to see the thread numbers, then run `thread 2` and `bt`, and GDB unwinds from thread 2's registers and stack memory. Selecting a different thread only changes which execution state the debugger looks at; both threads are still stopped where they were.

## 2. Reconstructing the Call Stack from Return Addresses

Knowing where the top of the stack is, can we read the return address directly? That depends on how much stack space `readBlock` used after entering the function.

The two simplified assembly excerpts below use Windows x64 as an example. Assume the compiler kept this call in place, and that `readBlock` allocates only 40 bytes of stack space on entry and pushes no registers of its own.

```asm
; the two call instructions in parse, other code omitted
    call readBlock
    call decode        ; execution resumes here after readBlock returns
```

```asm
; the body of readBlock
readBlock:
    sub  rsp, 28h      ; allocate 40 bytes
    ; ... read data; suppose the thread pauses here ...
    add  rsp, 28h      ; release these 40 bytes
    ret                ; pop the return address, back to parse
```

Executing `call` first pushes the address of the next instruction onto the stack, then jumps to the called function. The next instruction here happens to be `call decode`.

The x86-64 stack grows toward lower addresses, so allocating space uses subtraction and releasing space uses addition. The assembly `28h` and the C++ `0x28` are different spellings of the same value: 40 in decimal. Suppose `RSP` was `0x1030` before the call; following the order of execution gives the address at the top of the stack after each step.

| Instruction executed | `RSP` afterwards | What happened |
| --- | --- | --- |
| `call readBlock` | `0x1028` | pushes the 8-byte return address, transfers to `readBlock` |
| `sub rsp, 28h` | `0x1000` | leaves 40 bytes; execution then pauses inside the function body |
| `add rsp, 28h` | `0x1028` | on resuming, releases these 40 bytes |
| `ret` | `0x1030` | pops the return address, back to `call decode` |

Suppose the thread paused after the second step: neither `add` nor `ret` has run yet. To display `#1 parse`, the debugger simulates the effect of those two steps on a copy of the registers. All of this happens without resuming the thread.

![From the stack top 0x1000, skip 40 bytes toward higher addresses, read the return address at 0x1028, then step over 8 more bytes to recover the stack pointer from before the call.](/assets/img/debugger-impl-4-threads-call-stacks/debugger_x64_unwind-en.png)

The debugger first adds `0x28` to `0x1000`, getting `0x1028`. **`0x1028` is where the return address is stored on the stack**; the 8 bytes read from there are the address of the `call decode` instruction in `parse`. Stepping over those 8 bytes yields the stack pointer from before the call in `parse`: `0x1030`.

With the caller's instruction address and stack pointer in hand, the debugger can keep working outward. Restoring the caller's execution state frame by frame like this is called **stack unwinding**.

### Unwind Information

After reading the assembly it is easy to see that 40 bytes must be skipped. When the debugger meets an unfamiliar function, how does it know how much to skip?

Some functions pick a fixed position in the stack frame and keep its address in a register. That address is the **frame pointer**. If every call also saves the previous frame's pointer on the stack by convention, the debugger can walk back along that chain. But the compiler may omit frame pointers, so the debugger needs something else.

On Windows x64 the debugger can use `GetThreadContext` to obtain the register state of a paused thread. For a function like the one in the example, it can use `RIP` to find the function's entry in `.pdata`, which leads to the unwind information usually stored in `.xdata`. That record says how the function prologue adjusts the stack pointer, which registers it saves, and at which positions inside the function each step takes effect.

Why record positions at all? If the breakpoint sits exactly on the `sub rsp, 28h` instruction, that instruction has not executed and `RSP` is still `0x1028`. The top of the stack already holds the return address, and skipping another 40 bytes would instead read the wrong thing.

Unwind information gets the addresses back; symbol and line-number information then maps the addresses to function names and source lines. That also explains why a debugger can sometimes list a chain of return addresses yet show no matching source.

## 3. After a Task Leaves Its Thread

The two worker threads earlier each handled a file, so selecting the thread found its call stack. Now imagine a service that uses only a dozen or so OS threads while tens of thousands of tasks wait on network data. If you unwound all of those stacks, would you find where each task stopped?

Take Java virtual threads as an example. Suppose `readBlock` is waiting for network data: the runtime can unload the virtual thread from the OS thread responsible for running it. The latter is the **carrier thread**, and it goes on to handle another request. When the data arrives, the same virtual thread may resume from `readBlock` on a different carrier. The Go runtime likewise maintains its own user stack for every live goroutine, and its scheduler can hand a goroutine to different OS threads to run.

The same task can change threads, and the same thread can run different tasks one after another. If all you remember is the carrier thread's number, then the next time you pause, what you see may already be another request's call stack.

NLang maintains an **execution context** for each task, recording the task's number, its state, and the stack frames saved when it parks. The `threads` command of NLang's command-line debugger `ndb` lists exactly these execution contexts. Even when a task has no carrier for the moment, the debugger can still find it by number.

## 4. The Call Stack Inside the Virtual Machine

Rewrite the opening `parse` and `readBlock` as a script and let the virtual machine interpret it. A native debugger looking at the carrier's stack now may see nothing but the interpreter looping over bytecode. Where are the script's function calls saved?

In NLang, every time the interpreter executes a script function call it pushes a `CallFrame` record onto its own work stack and pops it when the function returns. This stack is the evaluation stack. In pseudocode, the fields the debugger mainly cares about are these.

```text
CallFrame {
    func       // which function this call invokes
    opPc       // which bytecode instruction inside the function execution has reached
    localsBuf  // storage area for this call's local variables
}
```

Suppose `main` in some task calls `parse` directly and `parse` calls `readBlock`. The frame array then holds `main`, `parse`, and `readBlock` from beginning to end. Reading the array from the end backwards lists `#0 readBlock`, `#1 parse`, and `#2 main`. The call relationships a native debugger has to infer from return addresses are already recorded here by the order of the array.

To show source line numbers, the virtual machine looks up each frame's `opPc` in that function's line-number table (a mapping from bytecode offsets to source lines). Even while `parse` is waiting for `readBlock` to return, the line that made the call can be read from `parse`'s own frame.

### Frame Handoff

While a task runs, its frames live on the carrier's evaluation stack. Take `thread.join`: the task that calls it cannot continue until another task finishes. If that other task has not finished, the virtual machine moves the waiting task's frames back into its execution context so the carrier can run other tasks. When the task resumes, whichever carrier picks it up retrieves those frames.

![A parked task hands its frames back and retrieves them when it resumes. ndb looks up frames through the selected execution context — the current carrier's evaluation stack or the saved copies — and cannot directly read another carrier's active stack.](/assets/img/debugger-impl-4-threads-call-stacks/debugger_vm_stack_lookup-en.png)

Running `t 2` in `ndb` selects context 2 and its frame 0. A following `bt` first queries the frame count, then reads the frames one by one. Which copy of the data is read depends on who holds these frames at that moment.

- If the task just hit a breakpoint on the current carrier, read that carrier's evaluation stack.
- If the task has already handed its frames back, read the saved frame array in the execution context.
- If another carrier is still executing the task, the current query cannot read its active stack directly. `threads` can list the task, but `bt` may have no frames to show.

The last case is one readers may find puzzling. If the virtual machine knows which carrier the task is running on, what goes wrong with reading that carrier's evaluation stack directly?

## 5. Concurrency Problems When Reading the Stack

Keep the example where `main` calls `parse` and `parse` calls `readBlock`. Suppose that while the debugger reads the stack, another carrier is still executing this task. The debugger has just read `#0` as `readBlock` when the function returns. The former `parse` becomes `#0` and `main` becomes `#1`. If the debugger then reads `#1`, the stitched-together result says `main` called `readBlock` directly. Each read is correct on its own; together they describe a call chain that never existed.

Would locking every read solve this? NLang uses the same lock to coordinate frame queries and frame handoffs, so one query never sees a half-handed-off stack. But the lock is released after each frame, and by the next query the stack may already have changed.

In a multi-carrier environment, after a breakpoint hits, the scheduler pauses dispatching new tasks, yet tasks already on other carriers may still keep running. That is why the debugger restricts cross-carrier stack reads.

Java's debugging interface also puts a time limit on stack-frame validity. Calling `ThreadReference.frames()` requires the target thread to be suspended already. Once the thread resumes execution, the `StackFrame` objects obtained earlier become invalid. Even if it stops on the same line again afterward, the frames have to be fetched anew.

### Wakeup Before Frame Handoff

While a frame handoff is half done, the scheduler cannot rashly let the task run again. Suppose task A calls `join(B)`: the scheduler has recorded that A waits for B, while the original carrier is still moving A's frames back into its execution context. At that moment, B finishes on another carrier.

The scheduler normally puts runnable tasks into the ready queue for idle carriers to pick up. If A goes into the queue the instant B ends, an idle carrier may pick up a task whose call stack is not complete. But if this wakeup is ignored, B — already finished — will never notify A again.

NLang records in the task's state whether the wait condition has been met, and in an internal boolean variable `framesParked` whether the frames have been handed back. The code that parks the frames and the code that wakes the task both check these two conditions under the same lock, and whichever finishes last puts A back in the queue.

| Event that happens first | Event that happens second | Who puts A back in the ready queue |
| --- | --- | --- |
| A parks its frames, still waiting for B | B ends and finds A's frames already in place | the code that wakes A |
| B ends and marks A `runnable`, frames not yet in place | A parks its frames and finds the wait lifted | the code that completes the frame handoff |

In the second order, there is a stretch during which A is already `runnable` but has not entered the ready queue. And even once A is in the queue, it must wait for a carrier to pick it before it can continue executing from `join`.

## 6. Reconstructing Wait Relationships from the Call Stack

If the call stack shows the program stopped on a `join` line, can we conclude that it is still waiting? The program below runs two experiments that change only the order of two lines of code.

`main` starts two worker tasks `a` and `b` with `thread.spawn`, then calls `thread.join` on each in turn to wait for them to finish — the same intent as the two `join` calls in the opening C++ code. NLang 0.13.22's `ndb` uses a single carrier thread: the main task parks its frames first, and only then do the worker tasks get a chance to run, matching the first order in the table above.

Save the program as `sample.n`, compile it with the compiler `ncc` into `sample.ncu`, then load it with `ndb` to start debugging.

```nlang
import thread;

int increment(int n) {
    return n + 1;
}

class Worker {
    public void run() {
        int n = 1;
        n = increment(n);
    }
}

int main() {
    Worker w = Worker{};
    Thread a = thread.spawn(w.run);
    Thread b = thread.spawn(w.run);
    thread.join(a);
    thread.join(b);
    return 0;
}
```

Type `b 4` to set a breakpoint on line 4 and `c` to continue. At the first hit, look at the task list and the current call stack.

```console
(ndb) threads
  0  parked-join  sample.main (sample.n:18)
* 1  runnable@0  sample.increment (sample.n:4)
  2  runnable  run (sample.n:0)
(ndb) bt
#0  sample.increment (sample.n:4)
#1  run (sample.n:10)
```

The `*` marks task 1 `a` as the one the debugger has selected; `@0` means carrier 0 still holds its frames. `runnable` is the state recorded by the scheduler: the task is not blocked waiting on a resource, and at this moment it is stopped at the debug breakpoint; `parked-join` means the task parked at `join` and is waiting for another task to finish.

`bt` lists `increment` and the `run` that called it. Where did `main`, which created the task, go? `thread.spawn` created a separate execution context for `run`. Between `main` and `run` there is a task-creation relationship; the single-stack call relationship exists only between `run` and `increment`.

Switching to context 0 finds `main`'s own stack.

```console
(ndb) t 0
* 0  parked-join  sample.main (sample.n:18)
(ndb) bt
#0  sample.main (sample.n:18)
```

At this moment `main` is waiting for `a` on line 18. Task 2 `b` also already has the entry frame for `run`, shown at `sample.n:0` because it has not started executing. Switching the query target neither woke `main` nor started `b` running.

Type `c` once more. At the second hit of the same breakpoint, what `threads` shows has changed.

```console
(ndb) threads
  0  runnable  sample.main (sample.n:18)
  1  finished
* 2  runnable@0  sample.increment (sample.n:4)
```

This time it is `b` running `increment`. `a` has finished, and the scheduler put `main` back in the ready queue. Because `b` was queued ahead of `main`, the carrier ran `b` first. `main` has not executed its next instruction yet, so the top of its stack still points at line 18.

Run `t 0` and `bt` now, and note `main`'s state and stack top. Then swap the two `join` calls on lines 18 and 19, rebuild, and repeat the experiment. When `b` hits the breakpoint, inspect `main` with the same commands. The two experiments produce exactly the same stack top, but different task states.

| Code on line 18 | `main`'s stack top | `main`'s state |
| --- | --- | --- |
| `thread.join(a);` | `#0  sample.main (sample.n:18)` | `runnable`, waiting to be dispatched |
| `thread.join(b);` | `#0  sample.main (sample.n:18)` | `parked-join`, still waiting for `b` |

After the swap, `main` waits for `b` first, and `b` is still stopped inside `increment`. The position on line 18 alone cannot tell "still waiting" from "the wait is over, but execution has not continued".

## Closing

The two threads at the start ran the same file-reading code, yet their stacks saved different return addresses. Following those back, the debugger finds `parse` in one and `copyFile` in the other. In NLang, a task's call chain does not change just because it changed carrier threads: find its stack frames by task number and you can reconstruct the chain.

The call stack tells us how far the program has come; the scheduling state tells us whether it can go on. When investigating a stop at a `join`, if the caller is still waiting, use the `join` argument to find the task it waits for and inspect that task's call stack. If the caller is already runnable, the question to chase is why it has not been scheduled yet.

## References

- [Windows threads and context switches](https://learn.microsoft.com/en-us/windows/win32/procthread/context-switches), [GetThreadContext](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getthreadcontext), and [x64 stack usage](https://learn.microsoft.com/en-us/cpp/build/stack-usage?view=msvc-170)
- [Unwind information on Windows x64](https://learn.microsoft.com/en-us/cpp/build/exception-handling-x64?view=msvc-170) and [StackWalk64](https://learn.microsoft.com/en-us/windows/win32/api/dbghelp/nf-dbghelp-stackwalk64)
- [GDB backtraces](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Backtrace.html) and [thread pause modes](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Thread-Stops.html)
- [Java virtual threads and carrier threads](https://docs.oracle.com/en/java/javase/21/core/virtual-threads.html), [ThreadReference.frames()](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/ThreadReference.html#frames()), and [the validity of StackFrame](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/StackFrame.html)
- [Goroutines and user stacks in the Go runtime](https://go.dev/src/runtime/HACKING)
- NLang 0.13.22's [frame queries](https://github.com/dliting/nlang/blob/v0.13.22/src/vm/VmExecutorDebug.cpp), [frame handoff](https://github.com/dliting/nlang/blob/v0.13.22/src/vm/VmScheduler.cpp), and [waiter wakeups](https://github.com/dliting/nlang/blob/v0.13.22/src/vm/VmSchedulerJoin.cpp)

- [Implementing a Debugger (Part 1): Where Breakpoints Stop](https://blog.csdn.net/DLite/article/details/172114827)
- [Implementing a Debugger (Part 2): Resolving and Binding Breakpoints](https://blog.csdn.net/DLite/article/details/172712334)
- [Implementing a Debugger (Part 3): Inspecting Variables at a Breakpoint](https://blog.csdn.net/DLite/article/details/172766867)
- [Implementing a Concurrent Language (Part 1): Choosing a Concurrency Model](https://blog.csdn.net/DLite/article/details/169451720)
- [Implementing a Concurrent Language (Part 2): Locks and Atomic Operations](https://blog.csdn.net/DLite/article/details/169552814)
- [Implementing a Concurrent Language (Part 3): Channels](https://blog.csdn.net/DLite/article/details/169618102)
- [Implementing a Concurrent Language (Part 4): Future/Promise and Multi-way Waiting](https://blog.csdn.net/DLite/article/details/169735225)
- [Implementing a Concurrent Language (Part 5): Timers and the Scheduler](https://blog.csdn.net/DLite/article/details/169837599)
- [Implementing a Concurrent Language (Part 6): Garbage Collection and Multiple Cores](https://blog.csdn.net/DLite/article/details/169937936)
- [Implementing a Concurrent Language (Part 7): Concurrency and Native Calls](https://blog.csdn.net/DLite/article/details/170124784)
- [Implementing a Concurrent Language (Part 8): Concurrency and the Embedded Language](https://blog.csdn.net/DLite/article/details/170183969)

## Appendix: Glossary

| Term | Meaning |
|---|---|
| **Stack frame** | the space one function call occupies on the stack, holding the return address, local variables, and some register values; released when the function returns |
| **Return address** | the address of the next instruction, pushed by the `call` instruction; execution resumes here after the called function returns |
| **Stack pointer (RSP)** | the register pointing at the current top of stack; decreases when stack space is allocated and increases when it is released |
| **Instruction pointer (RIP)** | the register pointing at the instruction about to execute; the debugger uses it to tell where a thread stopped |
| **Stack unwinding** | restoring the caller's execution state frame by frame in order to rebuild the whole call chain |
| **Unwind information** | records written by the compiler into `.xdata` and indexed by `.pdata`, saying how the function prologue adjusts the stack pointer, which registers it saves, and at which positions inside the function each step happens |
| **Frame pointer** | the fixed position in a stack frame used by convention to save the previous frame's pointer; the compiler may omit it, in which case the debugger relies on unwind information |
| **Carrier thread** | the host OS thread that actually executes a task; after a task parks it may continue on a different carrier |
| **Execution context** | NLang's scheduling unit, recording the task number, its state, and the stack frames saved while the task is not running; tasks with no carrier for the moment still exist by number |
| **Evaluation stack** | the interpreter's work stack while executing bytecode; the live `CallFrame`s of a running task live here |
| `CallFrame` | a record of one script function call, with the called function, `opPc` (which bytecode instruction inside the function execution has reached), and `localsBuf` (the storage area for this call's local variables) |
| **Frame handoff** | moving a parked task's `CallFrame`s from the carrier's evaluation stack back into its execution context, for a new carrier to retrieve when the task resumes |
| **Task state** | the scheduler's record of where a task stands: `runnable` can run, `parked-join` is parked at a `join`, `finished` has completed |
| **Ready queue** | the queue of tasks that meet the conditions to run, waiting for an idle carrier to pick them up |
| `framesParked` | an internal boolean marking whether a task's frames have been handed back to its execution context, checked under the same lock as the task state |
| **Line-number table** | one per function, mapping bytecode offsets to source lines; `bt` consults it with a frame's `opPc` when showing source lines |
| `ndb` | NLang's command-line debugger |

The examples and descriptions in this post correspond to NLang 0.13.22.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
