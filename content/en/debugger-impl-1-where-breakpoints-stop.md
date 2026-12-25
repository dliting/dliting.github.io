---
slug: debugger-impl-1-where-breakpoints-stop
title: "Implementing a Debugger (Part 1): Where Breakpoints Stop"
date: 2026-12-09
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172114827
  date: 2026-12-09
translated: 2026-12-24
---

A breakpoint stops the program at a chosen position so a person can inspect the call stack and local variables and confirm how far execution has gotten. For a breakpoint written on a source line to take effect, the debugger first has to work out two things: which bytecode offsets that line corresponds to, and how the program is brought to a halt once it reaches those offsets.

Drawing on NLang's implementation, this post first takes up three implementation routes — rewriting instructions, rewriting opcodes, and checking in the interpreter — and how each lands in different runtimes; then a program with a loop demonstrates what it means for one source line to bind several positions; next it explains how the line-number table maps source lines to bytecode offsets; and finally it covers what can be observed during a pause, and how pausing on a thrown exception catches the moment before the call stack unwinds.

## 1. Implementing Breakpoints

A breakpoint can be implemented at three levels: rewriting the machine instructions at the target position, rewriting bytecode opcodes, or checking each instruction as the interpreter dispatches it. The first two modify the code being executed, so reaching that code triggers the stop naturally; the third leaves the code untouched and relies on a check on the execution path.

The most direct level is machine instructions. When GDB sets a software breakpoint on x86, it replaces the first byte of the target instruction with `INT3` (opcode `0xCC`). The processor raises a breakpoint exception on executing that byte, the operating system notifies the debugger, and at that point the original instruction has not yet executed. Resuming cannot simply run on: `0xCC` is still in place, and the instruction pointer returning to that address would trigger the breakpoint again. The usual sequence restores the original byte, sets the instruction pointer back to the breakpoint address, single-steps through the original instruction, and then inserts `INT3` back. CDB on Windows sets the same kind of breakpoint with `bp`. The processor also offers a set of debug registers for execution breakpoints that modify no code, but their number is small.

Replacement can also happen at the bytecode level. HotSpot substitutes a breakpoint opcode for the target bytecode, V8 replaces the bytecode in a debug copy, and CPython's PEP 669 swaps in opcodes that report monitoring events on demand. The benefit is that machine code is left alone and only bytecode changes; the drawback is that patching usually has to happen at a safepoint — HotSpot stops its threads for this, and V8's route costs an extra copy of the bytecode in memory. In Java this mechanism is exposed through the JVM Tool Interface (JVM TI): the debugger registers breakpoints per method and per position inside the method, receives breakpoint events over the Java Debug Wire Protocol (JDWP), and then queries the paused thread's call stack and variables.

The interpreter changes no code and checks on the execution path. Once Lua enables a line hook it enters the tracing logic and looks up the source line from the instruction's position, with a cost that depends on whether the hook is enabled. NLang takes this route too: no code modification, and no separate debug version of the execution loop. Positions come from the line-number table (one per function, recording the offset-to-source-line correspondence), shipped with the artifact and already kept apart from the instructions; an earlier implementation had no such step — `ncc` used to insert a debug instruction recording the source line before every statement (repository `docs/dev/debugger_position_metadata_design.md`), the position hung off the instruction, and ordinary execution had to execute it too.

There is also the reverse route: instead of finding execution positions from a source line, map an execution position back to a source line. Most such mapping tables ship with the artifact: C/C++ puts them in DWARF's `.debug_line`, which can be stripped out and stored separately; the JVM puts them in the class file's `LineNumberTable`; CPython puts them in the code object's `co_lines()`. The lookup can also gain an extra mapping layer: when debugging bundled JavaScript, Chrome DevTools uses a source map to translate a running position back to the original source.

However a breakpoint is made to work, one hit walks the same few steps between the debugger and the VM: register the breakpoint, notify and pause on the hit, query the call stack and variables during the pause, and resume execution when the continue command arrives.

![The control flow of a single breakpoint hit: the message round-trips between the debugger and the VM.](/assets/img/debugger-impl-1-where-breakpoints-stop/debugger_vm_control_data_flow-en.png)

The three mechanisms part company on one point: who is charged for the instant the program stops — whoever rewrote the code has to put it back, whoever consults a table pays one extra check on the execution path. Positions must finally be displayed as source lines, and that too rests on debug information shipped with the artifact: C/C++ has DWARF's line-number table, NLang has one line-number table per function (expanded in section 3).

## 2. A Line Breakpoint on the Loop Head

In the program below, the `for` on line 10 occupies a single source line, yet pressing continue over and over stops on that same line every time. Run through it for real with NLang's command-line debugger `ndb`: the program is saved as `dbg_anchor.n`, and the breakpoint is set on line 10.

```text
import io;

int add(int a, int b) {
    int s = a + b;
    return s;
}

int main() {
    int total = 0;
    for (int i = 1; i <= 3; i = i + 1) {
        total = add(total, i);
    }
    io.print("total: ${total}");
    return 0;
}
```

Compile with NLang's compiler `ncc` (`ncc build dbg_anchor.n`), then launch the program with `ndb`. On launch `ndb` stops at the entry point by default — here that is the first statement of `main` on line 9. At that point type `b 10` to set the breakpoint, then run `c` (continue) three times.

```console
$ ndb dbg_anchor.ncu
Stopped: dbg_anchor.main (dbg_anchor.n:9)
(ndb) b 10
Breakpoint 1 at dbg_anchor.main (dbg_anchor.n:10)
(ndb) c
Breakpoint 1, dbg_anchor.main (dbg_anchor.n:10)
(ndb) c
Breakpoint 1, dbg_anchor.main (dbg_anchor.n:10)
(ndb) c
Breakpoint 1, dbg_anchor.main (dbg_anchor.n:10)
(ndb) info locals
total = 1
i = 1
```

All three output lines report breakpoint 1 hit, and all show the position as line 10. It looks like one place stopped three times; in fact three different positions inside the same line were each hit once — stopping before the initialization, before the first condition check, and before the first update of `i`. The next section's disassembly verifies that reading.

The variables prove only the third: `total` is already 1 and `i` is still 1, so the loop body has run once and the instruction updating `i` has not executed yet. If you want to stop once at the start of each loop body instead, set the breakpoint on line 11: that line holds a single statement and compiles to a single execution position.

## 3. Source Lines and Bytecode Positions

A record is a pair (bytecode offset, source line number); the offset is an instruction's position within the function's bytecode. Collected per function into a table and shipped with the artifact, these records are the line-number table. A source line can hold several statements, each statement has its own starting offset in the bytecode, the line-number table registers per statement start, and so the same line appears as several records. This is not an NLang-only convention: the DWARF line-number program mentioned earlier flags a statement's first address with `is_stmt`, and the JVM's `LineNumberTable` likewise allows several records for one line.

Execution must still answer "is this offset a statement start", so each function gets a bitmap as well: for every line-numbered record in the line-number table, the bit at that record's offset is set in the map. Records with line number 0 are compiler-generated synthetic code and set no bit. Others keep no separate map: DWARF's line-number records carry an `is_stmt` flag of their own, and GDB and LLDB read that flag into their line tables and consult it when deciding; NLang spreads the same flag into a bitmap indexed by offset, turning the lookup into one array subscript. The bitmap is built once at start-up and cached per function; with debugging enabled, reaching an offset checks that bit first. When no debug front end is installed (the layer that receives stop and query requests on the debugger's behalf), this check compiles out of the dispatch loop and the bitmap is never built.

The three stop points from the previous section (the statement-start positions reached by one execution) are exactly these records: `ndb` finds three records for line 10 and binds all three offsets to breakpoint 1. Every time one of these three positions is reached, the VM must decide whether to pause.

![The breakpoint on line 10 bound to three bytecode positions. After initialization the condition is checked; when the condition holds the loop body runs; after the loop variable is updated, control jumps back to the condition check.](/assets/img/debugger-impl-1-where-breakpoints-stop/debugger_model_loop_anchors-en.png)

The bitmap has exactly one use: the statement-start check. A frame stores no line number, only the offset currently being executed; when a backtrace or a debugger view needs a line number, that offset is looked up in the line-number table to find which record's range it falls in. The statement start is therefore the checkpoint: when execution reaches one, the debug hook (the integration point the VM leaves for the debugger) asks the session whether this position should stop.

The decision comes in two layers: the line-number table and the bitmap only say "a statement starts here, and this is its line number"; whether to stop is the session's call, and the session further distinguishes between an initial pause, a breakpoint hit, and a met step condition.

NLang's toolchain also includes a disassembler, `ndisasm`. Running `ndisasm -func dbg_anchor.main dbg_anchor.ncu` shows the line-number table in its landed form: hexadecimal offsets on the left, and the `; line N` at a line's end is one of the line-numbered records from that table.

The excerpt below pulls out the starting points of the initialization, the condition check, the loop body, and the update of `i`; the last line is the back-edge:

```text
000e: const_i32 1     ; line 10
001c: var_local 96    ; line 10
0036: var_local 88    ; line 11
005f: var_local 96    ; line 10
0079: jump ->001c
```

The back-edge lands on `001c`, exactly the condition-check record carrying `; line 10`; the back-edge itself sits on no statement start, so it has no line number. Reading off the line-number table, the line-10 breakpoint hits eight times in this example (the first three are the three seen in the previous section): the initialization once, the condition check four times, the update of `i` three times. At the last condition check `i` is already 4, the test evaluates to false, and the loop ends there.

The `import io;` on line 1 of `dbg_anchor.n` has no corresponding execution position; setting `b 1` gives `No statement at 1.`. GDB does the opposite: a breakpoint set on a comment line moves to the next line that has code, and the echo prints where the breakpoint actually landed, such as `line 4` — that line should be checked after setting.

NLang's compiler also offers the `--no-debug-info` option: compile with it and every line-number record is stripped from the artifact. The bitmap is still built but stays all zero (no records left to set bits), the debugger can bind no source breakpoints or single-step by statement for that code, and backtraces get no line numbers either. It is worth doing only when the artifact needs trimming.

## 4. State and Limitations During a Pause

Section 3 answered where the stops are; what remains is what happens after one. During a pause you can look up the source line that goes with the current position, the current frame's local variables, and the whole call stack; every one of these reads runs on the VM's own execution thread, and `ndb` reaches them only through read-only interfaces.

Most debuggers and the debugee live in separate processes, so one state read has to move data across a process boundary; `ndb` keeps the VM inside its own process, the reads complete in-process, and nothing is shipped across. The command line and the `--machine` mode used by the IDE share the same debug session; the only difference is output aimed at a person versus output meant for an IDE to parse.

Within the debug session's control, a read faces a scene that has already stopped: the one execution context (an independent flow of execution) that hit the breakpoint stops in place and opens a stop window — the stretch of time between the stop and the resumption of execution. The scheduler then closes the dispatch gate: the remaining execution contexts start no new dispatches, and those already running run until they reach their own next breakpoint or give up the scheduler; the stopped one never moves on. An all-stop debugger must first bring all threads to a halt at the same moment to guarantee that a snapshot read in one pass is mutually consistent; stopping only the one that hit and letting the other threads keep running keeps the stopped footprint minimal, at the cost that the scene you read represents only that instant. NLang chose the latter.

Whether debugee code may run during a pause differs from debugger to debugger. GDB's `call` and `print f()` invoke functions of the debugee (the program being debugged, called the inferior in GDB's documentation) while it is paused, and the costs and limits get a detailed treatment in a later post. NLang forbids it; the boundary it guards is "resume from exactly the original place": while reading, it executes no NLang code of the debugee, allocates no objects on the NLang heap, and lets no C++ exception propagate back into the VM's execution loop.

## 5. Pausing When an Exception Is Thrown

Breakpoints and stepping both happen on the normal execution path; an exception is a different path. Imagine a program reads a line of text and throws while converting it to an integer, with the caller handling it in a `catch`. If the only breakpoint sits inside the `catch`, then by the time the debugger stops that function's stack frame has already been removed, and the debugger never sees the input that was being processed. Pausing when the exception is thrown lets you inspect that frame and its callers while the call stack has not yet unwound — the input still sits in that frame's local variables.

Breakpoints of this kind — stopping when an exception is thrown — are usually called exception breakpoints (catchpoints): GDB's `catch throw`, WinDbg's `sxe eh`, and LLDB's `breakpoint set -E` are instances of one and the same mechanism, and NLang's `catch on` is its counterpart (the `catch` command in `ndb`, listed by `help` in version 0.13.22).

Type `catch on` at `ndb`'s initial pause, then continue with `c`. An exception thrown during the run pauses the debugger at the throw point first, even one a `catch` would ultimately take; there, `bt` shows the call stack and `info locals` shows the current frame's local variables, before the exception is let go to keep propagating.

When debugging a C++ program with GDB, `catch throw` sometimes lands first in the runtime library's throw code; looking up the stack with `bt` from there finds the frame that actually threw.

This post has three points: one source line can correspond to several pausable positions; breakpoints can be implemented at the level of instructions, opcodes, or the execution path; and NLang runs no debugee code during a pause. Pausing on a thrown exception is the same position-and-decision machinery carried onto the other path. GDB gives it a class of its own: catchpoints are a distinct kind of breakpoint, and `catch` and `break` form two separate command sets; NLang does not — `catch on` merely turns the exception breakpoint on, and an exception reaching the throw point borrows the same stop-point decision. How breakpoints land on concrete positions and what can be queried after a stop — later posts take those up.

## References

- GDB manual: [Setting Breakpoints](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Set-Breaks.html), [Setting Catchpoints](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Set-Catchpoints.html), [Debugging Optimized Code](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Optimized-Code.html)
- GDB internals docs: [The implementation of software breakpoints](https://www.sourceware.org/gdb/5/onlinedocs/gdbint.pdf#page=5)
- Intel Software Development Manual: [Breakpoint exception `#BP`](https://cdrdv2-public.intel.com/835781/325462-sdm-vol-1-2abcd-3abcd-4.pdf#page=3307)
- DWARF 5 standard: [Line-number programs (§6.2)](https://dwarfstd.org/doc/DWARF5.pdf)
- Microsoft debugger docs: [`bp` software breakpoint](https://learn.microsoft.com/en-us/windows-hardware/drivers/debuggercmds/bp--bu--bm--set-breakpoint-), [Controlling exceptions and events (`sxe`)](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/controlling-exceptions-and-events)
- OpenJDK HotSpot: [Setting and restoring the breakpoint opcode](https://code.googlesource.com/edge/openjdk/+/master/hotspot/src/share/vm/oops/method.cpp), [CPython PEP 669](https://peps.python.org/pep-0669/), [CPython PEP 626 line numbers](https://peps.python.org/pep-0626/), [Lua 5.4 debug hooks](https://www.lua.org/source/5.4/ldebug.c.html)
- Java debugging docs: [Architecture and the breakpoint event flow](https://docs.oracle.com/en/java/javase/21/docs/specs/jpda/jpda.html), [JVM TI](https://docs.oracle.com/en/java/javase/21/docs/specs/jvmti.html), [JDWP](https://docs.oracle.com/en/java/javase/21/docs/specs/jdwp/jdwp-spec.html)
- LLDB docs: [Breakpoint commands (including the GDB comparison)](https://lldb.llvm.org/use/map.html)
- Chrome and V8 docs: [DevTools debugging protocol](https://chromedevtools.github.io/devtools-protocol/tot/Debugger/), [V8 breakpoint implementation](https://chromium.googlesource.com/v8/v8/+/refs/heads/main/src/debug/debug.cc), [Source maps](https://developer.chrome.com/docs/devtools/javascript/source-maps)
- NLang tool manual: [ndb](https://github.com/dliting/nlang/blob/master/docs/user_manual/zh/cli-tools/ndb.md), [ncc](https://github.com/dliting/nlang/blob/master/docs/user_manual/zh/cli-tools/ncc.md), [ndisasm](https://github.com/dliting/nlang/blob/master/docs/user_manual/zh/cli-tools/ndisasm.md)

## Appendix: Glossary

| Term | Meaning |
|---|---|
| **breakpoint** | A marker that makes the program pause at a given source location; at set time the debugger consults the line-number table, and it resolves to one or more locations |
| **bytecode offset** | An instruction's position within a function's bytecode, starting from 0 |
| **line-number table** | One per function; maps the start of each offset range to a source line, with synthetic regions recorded as line number 0; shipped with the artifact |
| **statement start** | A statement's first offset in the bytecode; the line-number table registers per statement start, so a line holding several statements appears as several records |
| **bitmap** | A bit table, one per function, where one bit corresponds to one bytecode offset; a set bit means the offset is a statement start and reaching it requires one check for whether to pause; built only when debug hooks are installed |
| **stop point** | The statement-start location reached by one execution |
| **front end** | The layer installed in the VM that implements the stop callback and receives stop and query requests on the debugger's behalf |
| **debug hook** | The integration point the VM leaves for the debugger: installed, reaching a statement start calls back into the debugger; not installed, the check compiles out of the dispatch loop and the bitmap is not built |
| **debugee** | The program being debugged, called the inferior in GDB's documentation |
| **stop** | One occasion of a context reaching a position, halting there, and handing the scene to the debugger; while stopped, its call stack and local variables no longer change |
| **execution context** | An independent flow of execution, dispatched by the scheduler onto a thread to run |
| **stop window** | The exclusive period after a context stops in which the debugger presents that stop to the user: it opens when the context stops and closes when the user gives the resume command; only one stop is presented at a time, and later stops queue until it ends |
| **dispatch gate** | The gate the scheduler closes on new dispatches while a stop window is open: contexts are no longer dispatched to carriers to run, contexts already running on carriers are not recalled, and dispatching resumes only after all windows have closed |
| **exception breakpoint (catchpoint)** | A breakpoint that pauses when an exception is thrown, before the call stack has unwound |

The examples and descriptions in this post correspond to NLang 0.13.22.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
