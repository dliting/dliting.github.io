---
slug: debugger-impl-5-pausing-stepping
title: "Implementing a Debugger (Part 5): Pausing and Stepping in Concurrent Debugging"
date: 2026-12-25
series: NLang
lang: en
---

When one thread hits a breakpoint, do the other threads stop too? When you select one thread and step it, do the others take a step along with it?

Under GDB's default settings, when a breakpoint is hit, every thread in the same process pauses. After a step command is issued, the other threads may resume running too. Before the selected thread finishes its one step, another thread may already have run an entire function to completion.

This post starts with the pause policies of GDB and Java, then looks at how the NLang virtual machine handles several tasks hitting breakpoints one after another. Finally, two experiments with the same program show why swapping "continue" for "step over" can change even the order in which tasks run.

## 1. Pausing and Resuming Threads

Suppose thread A holds a mutex and hits a breakpoint before releasing it. Thread B is about to request the same lock. To work out what one step on B would do, two moments have to be told apart.

When A hits a breakpoint, the debugger must decide which threads stop along with it — this is the **pause scope**. Once the user finishes inspecting the scene and issues a "continue" or "step" command, the debugger must also decide which threads are allowed to resume — this is the **resume scope**. After a thread has permission to run, when it actually gets the processor is up to the operating system's scheduler.

GDB defaults to all-stop mode. In an ordinary debug session, select B and run `next` (step over), and the two threads go through the following sequence. The example assumes the lock-request statement executes successfully and that no other breakpoint or signal interrupts the step.

| Action | Thread A | Thread B |
| --- | --- | --- |
| A hits the breakpoint; the user selects B | paused, still holding the lock | paused, has not requested the lock yet |
| The user runs `next` on B | may keep running, with a chance to release the lock | tries to acquire the lock; if A has not released it, B must wait |
| B gets the lock, step completes | paused again | stopped at the next line |

Merely selecting B only changes the call stack and variables the debugger displays. A gets a chance to release the lock only once the `next` command is issued. GDB decides when the step is complete from B's execution progress, and along the way A can run through several statements.

To keep A still while B steps, run `set scheduler-locking step` on targets that support scheduler locking. That restricts the second stage in the table to B alone. B waits for A to release the lock while A sits paused in the debugger, so the step may never complete. When that happens, `show scheduler-locking` checks the setting.

Another common wish is that after A hits a breakpoint, B keeps running while the user inspects variables. That means changing the behavior of the first stage in the table instead. On some targets GDB supports non-stop mode, which stops only the thread that hit the breakpoint.

### Multiple Breakpoints at the Same Location

The Java Debug Interface (JDI) lets a debugger specify a suspend policy when it registers a breakpoint. A breakpoint request can require pausing all threads (`SUSPEND_ALL`), pause only the thread that hit the breakpoint (`SUSPEND_EVENT_THREAD`), or just report the event and let the program keep running (`SUSPEND_NONE`).

Suppose the debugger registers two breakpoint requests at the same bytecode location: one pauses only the current thread, the other pauses all threads. A thread runs into that location and both requests hit at once. The JVM puts the two events into one `EventSet` and handles them with the policy that pauses the most threads. So this time all threads stop.

### Pausing Task Dispatch

The virtual machine can also control execution when it schedules tasks. Many tasks take turns running on a small number of OS threads; the threads that execute tasks are **carrier threads**. The scheduler takes a task from the ready queue and hands it to an idle carrier thread — that handoff is **task dispatch**.

Take an NLang virtual machine with two carrier threads. Below, A, B, and C stand for three tasks.

| Task | Before A hits the breakpoint | After A hits the breakpoint |
| --- | --- | --- |
| A | runs on carrier thread 1 | stopped at the breakpoint; carrier thread 1 enters the debug callback |
| B | runs on carrier thread 2 | can still keep running on carrier thread 2 |
| C | waiting in the ready queue | cannot be dispatched for now, even though a carrier is free |

NLang forbids the scheduler from dispatching new tasks during a debug pause. The rule keeps C in the queue, but it does not interrupt B, which is already running. So B may hit a breakpoint while the user is still inspecting A's variables.

## 2. Handling Concurrent Breakpoints

Suppose A hits breakpoint 1 first and B then hits breakpoint 2. Both carrier threads must report their hits to the debug front end. There is only one front end: if both threads are waiting to read commands and the user presses "continue" once, who is supposed to answer?

The debugger protects the breakpoint table, the task id of whoever is handling commands, and the wait queue with a single **debug session state lock**. Carrier thread 1 first checks the breakpoint table under the lock and records which breakpoint A hit. Entering the pause callback, it takes the lock again, finds that nobody is handling commands right now, and registers task A's id. It then releases the lock, reports the stop to the front end, and waits for user input.

Meanwhile, carrier thread 1 still owns command handling, yet carrier thread 2 can already take the lock and check which breakpoints B hit. Seeing that A is still serving user commands, carrier thread 2 puts B's task id at the tail of the wait queue and reports its own stop when its turn comes.

![While A handles commands, B waits in the queue under the state lock; once A resumes, the task at the head of the queue takes over.](/assets/img/debugger-impl-5-pausing-stepping/debugger_stop_queue.png)

Two things have to be told apart here: **holding the lock** and **handling commands**. The lock is held only while shared data is read or written. Inspecting variables can take the user minutes; holding the lock the whole time would leave the other thread unable to even check the breakpoint table.

The pseudocode below starts after a breakpoint hit has been confirmed. `task id` names the task this pause belongs to, and `hit info` is kept by the carrier thread that entered the callback. Between the two locked sections, the front end can receive user commands.

```text
Holding the debug session state lock:
    if nobody is handling commands right now:
        command handler task id = task id
    else:
        wait queue.append(task id)
    while command handler task id != task id:
        condition variable.wait(debug session state lock)

report hit info to the front end
handle user commands until a resume command such as "continue" or "step" arrives

Holding the debug session state lock:
    command handler task id = wait queue.take front, or return empty
    condition variable.notify all waiters()
```

Carrier thread 2 releases the lock while waiting on the condition variable, which is what lets carrier thread 1 take the lock after receiving "continue" and hand command handling to the carrier thread that B is on. A woken thread must reacquire the lock before rechecking the id. Even if several threads wake at once, only the one whose turn it is can leave the loop.

### A Hit Still Reported After the Breakpoint Is Deleted

Suppose B is already queued. The user deletes breakpoint 2 while inspecting A, then presses "continue" — and the front end still reports B hitting breakpoint 2. Why?

Checking and deleting breakpoints share one lock. If the delete finishes first, B simply misses this breakpoint when it later passes the location. But if carrier thread 2 has already confirmed the hit inside the lock, the delete only affects later checks. B's task id sits in the wait queue, and the hit info sits on carrier thread 2's call stack. When B's turn comes, the debugger reports something that already happened before the delete.

NLang's two-carrier test calls `HasPendingStop(1)` repeatedly while A is paused and only deletes breakpoint 2 once task B is confirmed queued; the argument `1` is B's task id in the test. Replace that polling with "sleep 100 milliseconds" and, once machine load rises, B may not have checked the breakpoint table yet — the test would then verify a different timing instead.

## 3. Pause Count and Task Dispatch

Once A receives "continue", B can take over handling debug commands. Can C start running at that point?

B and C are both in a queue, but they are waiting for two different things. B already has a carrier thread and sits in the debugger's wait queue, waiting its turn to report the breakpoint. C has no carrier thread yet and sits in the scheduler's ready queue, waiting to run.

If the scheduler represented the pause with a single boolean, A and B hitting breakpoints one after another would each set it to true. The moment A cleared it on leaving the pause, C could start running while B was still paused.

NLang keeps a **pause count** of how many carrier threads are still in a debug pause. Carrier thread 2 has stopped executing B's code even while it waits in line, so it counts too. Suppose carrier thread 1 leaves the pause first; the count moves like this.

| Event | Pause count | Does the debug pause still block new dispatch |
| --- | --- | --- |
| A hits the breakpoint and starts handling commands | 1 | yes |
| B also hits one and queues, waiting to handle commands | 2 | yes |
| A leaves the pause, B is still handling commands | 1 | yes |
| B leaves the pause too | 0 | no |

At the third row the count drops to 1. A can run on again on its original carrier, because it never needs to requeue. If A and B share an object, A may still modify it while the user inspects B. C, on the other hand, gets a chance to be dispatched only once the count reaches zero.

Reaching zero only lifts the debug pause's ban on new dispatch. Who gets dispatched next still depends on which tasks are ready and on whether the user just issued "continue" or "step".

## 4. Stop Conditions for Stepping

When the user asks to "step over", how does the debugger decide the step has finished? Start with a single-threaded program.

```cpp
int calculate(int x) {
    return x * 2;
}

int main() {
    int a = 10;
    int b = calculate(a);  // step from here
    return b;
}
```

Assume the compiler kept the call and the debugger can pause on statements inside the function body and after the call. The program stops at `int b = calculate(a);`. Choosing "step into" follows the execution into `calculate`; choosing "step over" wants it to stop before `return b;`. Both operations run `calculate`; the difference is whether the debugger pauses inside the function.

Each unfinished function call owns one stack frame; the number of frames is the **call stack depth**. Ignoring frames created inside the runtime, the depth changes like this across the call.

| Execution point | Call stack (bottom to top) | Depth |
| --- | --- | --- |
| about to call `calculate` | `main` | 1 |
| about to run the multiplication | `main → calculate` | 2 |
| back in `main`, about to run `return b;` | `main` | 1 |

Stepping over from depth 1: while inside `calculate` the debugger sees depth 2 and lets the program run on. The step completes only when the program is back at depth 1 and reaches the next debuggable statement. A breakpoint on the way can still make the debugger stop early.

NLang's debug interface offers step into, step over, and step out. Implementing these in the interpreter, NLang records the stack depth `D` at the moment the command is issued. Each time the stepping task reaches another debuggable statement start, the debugger checks the matching condition.

| Step mode | Condition on the current stack depth | Effect in the example above |
| --- | --- | --- |
| step into | any depth | enter `calculate` from the call site |
| step over | less than or equal to `D` | run from the call site to `return b;` |
| step out | less than `D` | from inside `calculate` back to `main` |

Why does "step over" also allow a depth below `D`? Step from a function's last `return` statement, and the next pausable statement may already be in the caller.

In a concurrent program, another task may run `calculate` too, at the very same stack depth. NLang therefore also remembers the **step target**: the task selected when the step command was issued. Only that task's execution progress counts. Breakpoints, by contrast, apply to every task. If one location both satisfies the step condition and hits a breakpoint, NLang reports the breakpoint first.

## 5. Stepping and Task Scheduling

Suppose the main task runs `thread.join(b)` and has to wait for task `b` to finish before reaching the next line. If the debugger let only the main task run, who would execute `b`? The predicament closely mirrors the opening one: thread B waiting for thread A to release a lock.

NLang checks the step target's state before every dispatch. When the target is ready, the scheduler dispatches that task and nothing else, even if it sits at the tail of the queue. When the target is parked in a `join`, the scheduler lets other tasks run so the task it waits for gets a chance to finish. One precondition here: `join` reports its waiting state to the virtual machine explicitly. If a task blocks on a lock inside native code, the virtual machine may not know what it is waiting for.

The rule affects only **the next dispatch**. To see that clearly, run two experiments with `ndb`, the command-line debugger in NLang 0.13.22. It uses a single carrier thread, so it cannot reproduce section 2's case of two tasks in a debug pause at the same time, but it is well suited to watching the order in which tasks run.

Save the program below as `sample.n`, compile with `ncc build sample.n`, then start debugging with `ndb sample.ncu`. `main` spawns two worker tasks `a` and `b`, then waits for each to finish in turn at lines 14 and 15.

```nlang
import thread;

class Worker {
    public void run() {
        int n = 1;
        n = n + 1;                          // line 6, where this section sets the breakpoint
    }
}

int main() {
    Worker w = Worker{};                    // line 11, the first stop after loading
    Thread a = thread.spawn(w.run);
    Thread b = thread.spawn(w.run);
    thread.join(a);                         // line 14
    thread.join(b);                         // line 15
    return 0;                               // line 16
}
```

### Selecting a Task and Resuming Execution

`ndb` stops at line 11 first. Type `b 6` to set a breakpoint at line 6, then `c` to continue running. Once `a` hits the breakpoint, type `threads` to list the tasks, then `t 0` to select the main task.

```console
Stopped: sample.main (sample.n:11)
(ndb) b 6
Breakpoint 1 at run (sample.n:6)
(ndb) c
Breakpoint 1, run (sample.n:6)
(ndb) threads
  0  parked-join  sample.main (sample.n:14)
* 1  runnable@0  run (sample.n:6)
  2  runnable  run (sample.n:0)
(ndb) t 0
* 0  parked-join  sample.main (sample.n:14)
```

Task `a` is plainly stopped at a breakpoint, so why does it still show `runnable`? The scheduler records whether operations like `join` have blocked a task; the debugger separately records whether a task is paused by a breakpoint or a step. A `runnable` label therefore never proves the task is executing bytecode at that moment.

| Task | State shown by `threads` | What the pause actually is |
| --- | --- | --- |
| `main` | `parked-join` | stopped at line 14, waiting for `a` to finish |
| `a` | `runnable@0` | at its breakpoint; carrier thread 0 still holds its stack frame |
| `b` | `runnable` | already in the ready queue; no statement has run yet, so the line number reads 0 |

The asterisk `*` marks the task the debugger currently has selected. After `t 0` the asterisk moves from `a` to `main`, and `main`'s call stack and variables can now be inspected. Meanwhile `main` is still waiting for `a`, and carrier thread 0 still sits inside `a`'s debug callback.

### Continue and Step

In the first experiment, type `c` (continue) after `t 0`; at the next stop, check the task states with `threads`, then type `c` again to let the program finish. For the second run, restart `ndb`, repeat the commands up to `t 0`, and this time use `n` (step over); after the stop, look at `threads` again.

| Resume command | Next stop | State of the other task then |
| --- | --- | --- |
| `c` | `b` hits the breakpoint at line 6 | `main` is ready, still at line 14 |
| `n` | `main` steps to line 15 | `b` is ready and has not started executing |

In both experiments, `a` is the first task to run after execution resumes. Returning from the debug callback, the carrier thread simply picks up the very statement `a` had stopped on. Selecting `main` and typing `n` only names `main` as the task that must complete the step; `main` is woken only after `a` runs to completion.

The two runs part ways at the following dispatch. `b` was queued long ago, and the freshly woken `main` lines up behind it. Typing `c`, the scheduler takes `b` in this example's queue order. Typing `n`, it finds the step target `main` ready and takes `main` ahead of `b`.

![With continue, b hits the breakpoint first; with a step, main stops at line 15 first.](/assets/img/debugger-impl-5-pausing-stepping/debugger_step_target.png)

### A Step Interrupted by a Breakpoint

Picking up the second experiment, `main` is confirmed stopped at line 15. Press `n` once more. The next line is `return 0;`, yet the debugger shows line 6 again.

```console
(ndb) n
Breakpoint 1, run (sample.n:6)
(ndb) threads
  0  parked-join  sample.main (sample.n:15)
  1  finished
* 2  runnable@0  run (sample.n:6)
```

This time `main` executed `thread.join(b)` and must wait for `b` to finish, so the scheduler lets `b` run — and the breakpoint at line 6 applies to both worker tasks. In the output, `Breakpoint 1` is the breakpoint number, and the `2` beside the asterisk is the task id. `b` has hit the breakpoint while `main` has not finished its step.

The debugger now has `b` selected. Select `main` again and issue one more step command, and once `b` finishes, execution lands back at line 16.

```console
(ndb) t 0
* 0  parked-join  sample.main (sample.n:15)
(ndb) n
Stopped: sample.main (sample.n:16)
```

## Summary

Back to the opening example. When A hits a breakpoint, the pause policy decides whether B stops too. When B is stepped, the scheduler-locking setting decides whether A gets a chance to release the lock. As for when the step finishes, the debugger tracks B's execution progress.

Inside the virtual machine, which task is selected, which task is meant to complete the step, and which task runs first are three separate questions. In the experiment, selecting `main` and typing `n` made `main` the step target, yet `a` ran first. If a step stops unexpectedly on another task, check the pause reason and the task id first, then find out what the original task is waiting on. If the trouble shows up only while stepping, set a breakpoint at the target line and use "continue" instead, then compare the two dispatch orders.

## Appendix: Glossary

| Term | Meaning |
|---|---|
| **pause scope** | which threads stop when a debug event occurs |
| **resume scope** | which threads are allowed to run after a continue or step command is issued |
| **all-stop mode** | when one thread stops at a breakpoint, the other threads in the same process pause with it |
| **non-stop mode** | a breakpoint may pause only the thread that hit it, while the other threads keep running |
| **scheduler-locking** | a GDB option that decides which threads may execute while stepping or continuing |
| **suspend policy** | a per-request option in JDI that decides which threads pause when an event fires: `SUSPEND_ALL`, `SUSPEND_EVENT_THREAD`, or `SUSPEND_NONE` |
| **carrier thread** | the OS thread the virtual machine uses to run tasks; one carrier runs one task at a time |
| **task** | the unit the virtual machine schedules, executed by a carrier thread |
| **context id** | the id that identifies a task inside the virtual machine; the debugger uses it to tell tasks apart |
| **pause count** | how many carrier threads are still in a debug pause; at zero, the pause no longer blocks new dispatch |
| **ready queue** | the scheduler's queue of runnable tasks waiting to be dispatched |
| **wait queue** | holds the task ids that have hit breakpoints but have not yet taken over command handling |
| **breakpoint table** | the table of set breakpoints, checked by every carrier thread under the state lock |
| **step in / over / out** | the three step modes; in NLang, a step is judged complete by combining task id and stack depth |
| **step target** | the task selected when the step command is issued; only it can complete this step |
| **runnable** | the task is not parked by any wait; it may already be on a carrier or still queued |
| **parked-join** | a task state listed by `ndb`: the task waits at a `join` for another task to finish |

## References

### External Documentation

- GDB's [all-stop mode and scheduler locking](https://sourceware.org/gdb/current/onlinedocs/gdb.html/All_002dStop-Mode.html) and [non-stop mode](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Non_002dStop-Mode.html)
- The Java Debug Interface's [event suspend policies](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/request/EventRequest.html), [event sets](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/event/EventSet.html), [event queues](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/event/EventQueue.html), and [step requests](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/request/StepRequest.html)

### Project Source and Tests

- NLang's [pause and step decisions](https://github.com/dliting/nlang/blob/v0.13.22/src/vm/DebugSessionController.cpp) and [task dispatch](https://github.com/dliting/nlang/blob/v0.13.22/src/vm/VmScheduler.cpp)
- NLang's two-carrier test: [test_debugger_k7.cpp](https://github.com/dliting/nlang/blob/v0.13.22/tests/test_vm/test_debugger_k7.cpp), see `second_freezer_queues_and_keeps_its_hit`

### Concurrency Implementation Series

- [Implementing a Concurrent Language (Part 1): Choosing a Concurrency Model](https://blog.csdn.net/DLite/article/details/169451720)
- [Implementing a Concurrent Language (Part 2): Locks and Atomic Operations](https://blog.csdn.net/DLite/article/details/169552814)
- [Implementing a Concurrent Language (Part 3): Channels](https://blog.csdn.net/DLite/article/details/169618102)
- [Implementing a Concurrent Language (Part 4): Future/Promise and Multi-way Waiting](https://blog.csdn.net/DLite/article/details/169735225)
- [Implementing a Concurrent Language (Part 5): Timers and the Scheduler](https://blog.csdn.net/DLite/article/details/169837599)
- [Implementing a Concurrent Language (Part 6): Garbage Collection and Multiple Cores](https://blog.csdn.net/DLite/article/details/169937936)
- [Implementing a Concurrent Language (Part 7): Concurrency and Native Calls](https://blog.csdn.net/DLite/article/details/170124784)
- [Implementing a Concurrent Language (Part 8): Concurrency and the Embedded Language](https://blog.csdn.net/DLite/article/details/170183969)

### Debugger Implementation Series

- [Implementing a Debugger (Part 1): Where Breakpoints Stop](https://blog.csdn.net/DLite/article/details/172114827)
- [Implementing a Debugger (Part 2): Resolving and Binding Breakpoints](https://blog.csdn.net/DLite/article/details/172712334)
- [Implementing a Debugger (Part 3): Inspecting Variables at a Breakpoint](https://blog.csdn.net/DLite/article/details/172766867)
- [Implementing a Debugger (Part 4): Threads and Call Stacks in Concurrent Debugging](https://blog.csdn.net/DLite/article/details/172875716)

The examples and descriptions in this post correspond to NLang 0.13.22.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
