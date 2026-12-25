---
slug: debugger-impl-3-inspecting-variables
title: "Implementing a Debugger (Part 3): Inspecting Variables at a Breakpoint"
date: 2026-12-20
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172766867
  date: 2026-12-20
translated: 2026-12-24
---

In GDB you run `print cache.value` and the cache comes back empty. Then you run `print cache.get()`, look at `cache.value` again, and it holds data. You have not pressed "continue" even once — who filled the cache?

If `get()` loads data from a database and writes it back into the cache on a miss, that second command alone is enough to change the scene. Both commands start with `print`: one reads a field, the other makes the debugee execute a function call.

## 1. Function Calls in a Debugger

By default GDB allows calling functions in the debugee. When investigating this kind of problem, start by running `set may-call-functions off`. Try calling `cache.get()` again and GDB refuses. The switch restricts function calls only; you can still change variables with assignment expressions.

In a multithreaded program, even a method that only reads data can leave a debugger waiting forever. Suppose thread A of a Java program hits a breakpoint and thread B pauses along with it, and at that moment B holds a lock. The debugger now has A call some object's `toString()` to display its contents, and that method happens to need the lock B holds. If only A resumes, A waits indefinitely for the paused B to release the lock.

The Java Debug Wire Protocol (JDWP) accounts for this deadlock. When a debugger invokes a method through `ObjectReference.InvokeMethod`, the thread executing the method must be suspended because of a debug event. By default the virtual machine performs one resume operation on every thread suspended by debug events or commands, giving the other threads a chance to release their locks. If a thread was suspended more than once, a single resume is not enough to get it running again. After the call finishes, the virtual machine suspends all threads once more.

A debugger can also pass `INVOKE_SINGLE_THREADED` to resume only the target thread, but then the deadlock described above may happen.

When chasing a concurrency problem, if the IDE's variables window calls `toString()` on its own, turn that feature off for a while and inspect the fields directly.

## 2. When Variables Are Visible

Looking at fields directly has a prerequisite too. The debugger must know where a variable is stored and how to interpret the value inside it. NLang's command-line debugger `ndb` lets you watch both steps.

Save the program below as `dbg_shallow.n`. The local variable `it` refers to an `Item` object, whose `loc` field in turn refers to a `Point` object.

```text
import io;

class Point {
    public int x;
    public int y;
}

class Item {
    public string name;
    public Point loc;
}

int main() {
    Item it = Item{name: "widget", loc: Point{x: 1, y: 2}};
    int[] nums = [10, 20, 30];
    char c = '中';
    io.print(it.name);
    return 0;
}
```

Run `ncc build dbg_shallow.n` to compile, then start the debugging session with `ndb dbg_shallow.ncu`. The program stops before the first statement of `main`. Inspect `it` and `nums` first.

```console
Stopped: dbg_shallow.main (dbg_shallow.n:14)
(ndb) p it
it = null
(ndb) p nums
No local 'nums' in frame 0.
```

Neither variable has been initialized yet — why does one print `null` while the other cannot be found at all?

On entry to `main`, the virtual machine has already reserved storage for both variables in the stack frame. Each variable has its own storage cell, usually called a slot. `ndb` also uses the current instruction position to decide whether execution has reached a variable's declaration. Line 14 is about to initialize `it`, so `it` is already visible, and its slot still holds a null reference. `nums` does not become visible until line 15.

Now set a breakpoint at line 17. By the time execution reaches `io.print`, all three local variables have been initialized.

```console
(ndb) b 17
Breakpoint 1 at dbg_shallow.main (dbg_shallow.n:17)
(ndb) c
Breakpoint 1, dbg_shallow.main (dbg_shallow.n:17)
(ndb) p it
it = Item{name="widget", loc=<Point>}
(ndb) p it.loc
No local 'it.loc' in frame 0.
(ndb) p nums
nums = int[3]{10, 20, 30}
(ndb) p c
c = '中' (U+4E2D)
```

## 3. From Variable Name to Heap Object

The fact that `p it` can show `name` and `loc` means the debugger has already found the `Item` object on the heap. How does it get from a variable name to that object?

Run `ndisasm -func dbg_shallow.main dbg_shallow.ncu` to see the disassembly. Two instructions that access `it` are excerpted below.

```text
0043: assign 80
00b8: var_local 80 ; line 17
```

The `0043` and `00b8` on the left are the two instructions' offsets within the function's bytecode, written in hexadecimal. The `80` on the right is a decimal byte offset measured from the start of the current stack frame's local variable area. `assign` writes an object reference into that slot, and the `var_local` on line 17 is about to read the reference out of it.

![Local variable it sits at offset 80 in the stack frame's local variable area, holding a reference to the Item object on the heap.](/assets/img/debugger-impl-3-inspecting-variables/debugger_freeze_locals-en.png)

The debugger does not need to execute `var_local` to get this reference. The compiler recorded `it`'s name, type, and storage offset; with that metadata the debugger reads the current stack frame and displays the object according to `Item`'s field layout. Even if the next instruction never uses `it` at all, the variable is still inspectable. In a recursive call, every invocation has its own stack frame, so the same offset can stand for a different value.

In an optimized native program, the same variable may live in a register for a stretch and later be written back to the stack. DWARF debug information can describe, with a **location list**, how to retrieve the value for each range of instruction addresses. If the program stops at an address where the debug information is not enough to recover the variable's value, GDB may print `<optimized out>`. Even while the variable is still in scope in the source, the debugger is not guaranteed to read it.

### Reading and Displaying Fields

The example also contains an apparent contradiction. `p it` lists `loc`, yet `p it.loc` says the variable cannot be found.

The reason is that `ndb`'s `p` command accepts only local variable names. It searches the current stack frame for a variable named `it.loc` and never parses the dot as a field-access operation.

`ndb` expands only one level of object fields; for a nested object it prints the type name, which is why you see only `<Point>`. This keeps the output volume under control. Picture a doubly linked list: if every node printout recursively expanded `prev` and `next`, following `next.prev` would return to the original node immediately.

Read-only inspection can still support level-by-level expansion. An IDE, for example, can wait until the user expands `loc` and only then follow the object reference to read `x` and `y`, never calling a method on the object along the way. The current version of `ndb` offers only the first-level preview.

## 4. Implementing Read-Only Inspection

`ndb` and the NLang virtual machine run in the same process. After the program hits a breakpoint, the debug session notifies the front end through `OnStopped`, then calls `WaitUntilResume` to wait for execution to resume. Only during this pause may the front end query the call stack and variables through the read-only interface.

In this interface, the front-end code runs on the virtual machine's own execution thread and must respect three constraints.

- **Do not execute NLang code.** Read fields directly when displaying an object, avoiding a `toString()` call that could change state or even hit a breakpoint again.
- **Do not allocate objects on the NLang heap.** The garbage collector already treats the current thread as paused and may start scanning the heap at any moment. When the debugger needs to assemble display text, it can allocate buffers on the C++ side.
- **Do not let C++ exceptions cross the callback boundary.** If an exception propagates outward along the call stack, it may skip the cleanup steps before execution resumes.

## 5. Paused Threads and Garbage Collection

Put the earlier single-threaded example into a program with two worker threads. Thread A hits the breakpoint at line 17, thread B is still running, and a garbage collection (GC) that must pause all executing threads is then triggered.

Normally, the virtual machine waits for every executing thread to reach a safepoint, confirming that none will keep modifying the heap, before starting a collection. If A is stopped in the debugger waiting for user input and GC is waiting for A to run to the next safepoint, then as long as the user does not press "continue", B cannot return from that collection either.

Two GC phases have to be told apart here. **During synchronization, GC does not need to wait for A, which is already paused. When scanning root references, GC still has to examine A's stack.**

![With thread A paused, GC only waits for the still-running B to reach a safepoint. While scanning A's stack, GC starts from local variable it, follows Item's loc field, and finds the Point object.](/assets/img/debugger-impl-3-inspecting-variables/debugger_freeze_gc-en.png)

When A enters the debugger's paused state, the virtual machine removes it from the threads GC has to wait for. If a GC is already waiting, A's exit counts as reaching a safepoint as well. If A happens to be the last thread to arrive, that collection completes first, and only then does A wait for debug commands. When the user asks to resume execution, A must rejoin GC synchronization first. If a collection is in progress, A must wait for it to finish before it can execute.

Meanwhile, A's stack frame stays on its original worker thread. The object references the stack holds are where GC starts tracing live objects — these are **GC roots**. In this example, the collector finds `Item` from the local variable `it`, then follows `loc` to find the `Point`. Even if those two objects have no other references, they must be kept alive. The debugger shows only one level; the collector keeps following the references further.

### Temporary References and GC Roots

Some references have no name in the source at all, and GC must not miss them either. Assume a left-to-right evaluation order and a program computing `f(g(), h())`. `g()` has just returned a new object when `h()` triggers a GC. At this point `f` has not started executing, and no local variable in the source receives the result of `g()`. If the collector scanned only the variables `info locals` can list, that object could be collected before it is ever passed to `f`.

NLang stores this kind of intermediate result in the stack frame as an anonymous temporary. The compiler marks every non-parameter slot with two bits. One bit says the slot may hold a string handle; the other says it may hold a heap object index. If both bits are zero, GC skips the slot. If both are one, it checks the slot under both possibilities separately.

The debugger filters visible variables by declaration position. GC looks for possible references by slot type, and it examines even the temporaries that have not been passed to `f` yet.

### Shared Data During a Pause

During a debug pause, NLang stops the scheduler from dispatching new execution contexts. Code already running on other worker threads may still carry on. Suppose A placed the object `it` points at into a shared queue before hitting the breakpoint: B may take it out and change `name`. Run `p it` twice in a row and the reference stored in A's slot has not changed, yet the name on display may differ.

Back to the cache problem from the opening. If the data changed between two inspections, first check whether the variables window called a method in the program, then look at which other threads can write to the same object. Both of these can happen before you ever press "continue".

## References

- [GDB manual · Calling Program Functions](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Calling.html)
- [DWARF 5 standard · Section 2.6, Location Descriptions](https://dwarfstd.org/doc/DWARF5.pdf)
- [JDWP specification · ObjectReference.InvokeMethod](https://docs.oracle.com/en/java/javase/21/docs/specs/jdwp/jdwp-protocol.html#JDWP_ObjectReference_InvokeMethod)
- [Implementing a Debugger (Part 1): Where Breakpoints Stop](https://blog.csdn.net/DLite/article/details/172114827)
- [Implementing a Debugger (Part 2): Resolving and Binding Breakpoints](https://blog.csdn.net/DLite/article/details/172712334)

The examples and descriptions in this post correspond to NLang 0.13.22.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
