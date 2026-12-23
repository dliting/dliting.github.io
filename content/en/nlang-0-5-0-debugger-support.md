---
slug: nlang-0-5-0-debugger-support
title: "NLang v0.5.0: Debugger Support"
date: 2026-09-10
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/164818503
  date: 2026-09-10
translated: 2026-12-23
---

From 0.1.0 to 0.5.0, NLang spent this stretch of time doing basically one thing: debugging support.

## 1. The ndb command-line debugger (0.4.0)

First came the command-line ndb (0.4.0). You run `ndb app.nmod`, and the command style is copied from gdb:

- breakpoints can be set by `file:line`, by line, or by function name; `i b` lists them, `d` deletes;
- `c` continues; `s/n/f` are the three step commands; `bt` prints the call stack; `frame n` switches frames;
- `info locals` and `p name` inspect variables; `l` is the source window; `x` disassembles the current frame;
- `catch on` stops at the point where an exception is thrown, with the stack and locals still alive.

The initial-stop behavior matches gdb's `start`; ndb's exit code is the exit code of the program being debugged. The bytecode format changed once in this cycle, so old .nmod files need recompiling.

## 2. Integrated debugging in the nide IDE (0.5.0)

Then 0.5.0 brought debugging into nide. Press F5 and you're debugging — it builds first, then runs to the first breakpoint; F5 again continues. F9 or a click on the gutter beside a line number sets a breakpoint; F10/F11/Shift+F11 do the three step commands.

While stopped, the "Debug" tab of the output pane shows the session state, the call stack, and the current frame's locals; clicking a frame jumps to the corresponding line.

Shift+F5 terminates at any moment, including inside infinite loops and native calls — that's a hard guarantee: it kills the process outright.

## 3. Architecture

A side note on the architecture: nide does not link against the virtual machine. It runs `ndb --machine` as a subprocess, and the two sides talk over a very small line-based protocol.

The embedding side also gained an IHostIo interface, letting the host take over program output and declare that there is no standard input (in which case `io.readLine` throws an IOException instead of trying to read the host's stream).

## 4. Implementation route: how it differs from gdb

The implementation route diverges quite a bit from C debuggers.

gdb-style debuggers are external processes that take no part in program execution: they set breakpoints through the OS's debug interface by rewriting machine code (on x86, replacing the first byte of an instruction with INT3), single-step using the CPU trap flag, and recover variable names and line numbers from a separate debug-information section such as DWARF.

NLang's approach is closer to the Java and JavaScript debuggers — debugging support lives inside the virtual machine:

- the interpreter has a line-number checkpoint before every statement; a breakpoint is just a table lookup at a checkpoint;
- on a hit, the callback doesn't return, and the program freezes on the spot;
- single-stepping doesn't use the CPU trap either — it records the stack depth and waits for the next checkpoint to arrive.

The call stack and local variables are already in the VM's hands (compiled into the .nmod along with the bytecode), so no separate debug-info file is needed. The little line protocol between nide and ndb plays, structurally, the same role as JDWP or the Chrome DevTools Protocol.

## 5. Other changes

The language itself saw only one semantic change during this period: from 0.3.0, `&&` and `||` short-circuit (previously both sides were evaluated).

The IDE also gained a "recent files" menu, and the repository's version numbers are now all derived from a single VERSION file at the root.

## 6. Downloads

As always, the Windows installer and the no-install zip are up on GitHub Releases:

- Repository: [https://github.com/dliting/nlang](https://github.com/dliting/nlang)
- Downloads: [https://github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
