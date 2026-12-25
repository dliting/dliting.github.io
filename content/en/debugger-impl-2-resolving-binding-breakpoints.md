---
slug: debugger-impl-2-resolving-binding-breakpoints
title: "Implementing a Debugger (Part 2): Resolving and Binding Breakpoints"
date: 2026-12-19
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172712334
  date: 2026-12-19
translated: 2026-12-24
---

In GDB, setting a breakpoint on a C++ function template with a single `break t.cc:3` on one line of the template definition — why does `info breakpoints` then list two locations, `1.1` and `1.2`? Conversely, if you set one breakpoint by function name and then another on the first statement of the function body, will the program stop twice when it reaches that statement?

A debugger looks up instruction locations by function name or source line; this step is called **resolving**. Attaching those locations to breakpoints is called **binding**. One breakpoint can be bound to multiple locations, and several breakpoints can share the same location.

## 1. One Breakpoint, Multiple Locations

A C++ compiler can generate several machine-code copies for the same function template. For example, `max<int>` and `max<double>` have function bodies coming from the same source, yet their instruction addresses may differ. If you set a breakpoint on a line inside the template definition and both copies keep debug information for that line, GDB may find two addresses. Run `info breakpoints`: the breakpoint's address column shows `<MULTIPLE>`, and each location gets its own line underneath — first the location number, then in order the enabled flag, the address, and the instantiated signature, followed by the source file and line number, for example `1.1  y  0x… in max<int>(int, int) at t.cc:3` (`y` is the enabled flag; after `disable 1.2` it becomes `n`). When the breakpoint was set, GDB first printed a line reading `(2 locations)`.

`1` is the breakpoint number; `1.1` and `1.2` identify the two locations it is bound to. To follow only the integer version, compare the two signature lines, find the one belonging to the floating-point version — say it is `1.2` — and run `disable 1.2` to disable only that location, while `disable 1` disables the entire breakpoint. The location number is written after the breakpoint number, separated by a dot; `enable` accepts the same form.

The locations a breakpoint is bound to can also change as the program runs. If a shared library the program loads contains another instance of the same template, GDB adds the newly found location under the original breakpoint. When no location is found at all, GDB can keep the breakpoint first and resolve it after the shared library is loaded. This is a pending breakpoint.

In Java, even for a single method, one source line may correspond to several non-contiguous stretches of bytecode. `Method.locationsOfLine` in the Java Debug Interface (JDI) returns the starting location of each stretch. A debugger that wants to cover them has to create one `BreakpointRequest` per location (`EventRequestManager.createBreakpointRequest`) and enable them one by one. If it takes only the first item of the returned list, then when the program reaches another stretch of bytecode the breakpoint will not fire, even though the same source line is executing.

## 2. One Stop, Two Breakpoints Reported

Back to the second question from the opening. The experiment uses NLang's command-line debugger `ndb`: the sample file is named `pair.n`, and line 2 deliberately puts the addition and the return statement together, to make it easy to observe which statements each of the two breakpoints covers.

```text
int add(int a, int b) {
    int s = a + b; return s;
}

int main() {
    int x = add(1, 2);
    int y = add(x, 3);
    return 0;
}
```

Compile with NLang's compiler `ncc` (`ncc build pair.n`), then open the artifact with `ndb pair.ncu`. First set a breakpoint by function name, then set one on line 2.

```console
$ ndb pair.ncu
Stopped: pair.main (pair.n:6)
(ndb) b pair.add
Breakpoint 1 at pair.add (pair.n:2)
(ndb) b 2
Breakpoint 2 at pair.add (pair.n:2)
(ndb) c
Breakpoint 1, 2, pair.add (pair.n:2)
(ndb) i b
  1  pair.add (pair.n:2)  hits=1
  2  pair.add (pair.n:2)  hits=1
```

The program stopped only once; `ndb` lists every number this stop satisfies, and each reported number gets one hit recorded. This differs from GDB: with two breakpoints on the same instruction, GDB's stop report corresponds to only one of them.

`ndb` follows GDB's abbreviations: `i b` is the same as `info break`, listing the breakpoint table's numbers, locations, and hit counts.

Run `c` once more; the program still stops on line 2, but this time only breakpoint 2 is reported.

```console
(ndb) c
Breakpoint 2, pair.add (pair.n:2)
(ndb) i locals
a = 1
b = 2
s = 3
(ndb) i b
  1  pair.add (pair.n:2)  hits=1
  2  pair.add (pair.n:2)  hits=2
```

The arguments are still 1 and 2, so the first call has not finished. The local variable `s` already equals 3: the addition has just been computed, and what runs next is `return s;`. This spot is also an execution location on line 2, but it is not the beginning of the function: breakpoint 1 is registered by function name and binds only the function's first statement, so this time only breakpoint 2 hits. In `ndb`, whether a stop reports a given breakpoint depends on whether this location is in that breakpoint's location list, not on number order.

![Function breakpoint 1 bound to offset 0000; line breakpoint 2 bound to offsets 0000 and 0018. The first stop reports both numbers, the second reports only breakpoint 2.](/assets/img/debugger-impl-2-resolving-binding-breakpoints/debugger_breakpoint_bindings-en.png)

## 3. From the Line-Number Table to the Breakpoint Table

Which instructions line 2 corresponds to in the artifact is recorded in the line-number table covered in the first post; here we look only at its distribution in this example. `pair.add` compiles to the following (`ndisasm -func pair.add pair.ncu`; the output also contains the module and class tables, but only the bytecode section is kept here and the indentation is omitted; the left side is the bytecode offset, and the `; line` at the end of a line is filled in by the disassembler from the line-number table):

```text
0000: var_local 0     ; line 2
0003: assign 64
0006: var_local 8
0009: assign 72
000c: add<int> 64 72
0012: var_local 64
0015: assign 80
0018: var_local 80    ; line 2
001b: assign 16
001e: var_local 16
0021: return
0022: var_local 16
0025: return
```

A quick scan shows that line 2 corresponds to two offsets in this stretch: `0000` and `0018`. In the line-number table that is exactly two records, each carrying an offset and the line number it belongs to. Recorded on the debugger's side, these two offsets become this breakpoint's locations in the breakpoint table. A location in the table is pinned down by two numbers: the function's index in the artifact's function table, and the instruction's bytecode offset within that function; offsets of different functions all start from zero, so the offset alone cannot tell functions apart. How the breakpoint table stores all this comes up below.

When setting a function breakpoint, `ndb` looks up functions whose name matches and takes each function's first record that carries a line number, which is its first location; here `pair.add` matches only one function, and breakpoint 1 binds to offset `0000`. When setting a line breakpoint, `ndb` collects all records for that line in the specified file, so breakpoint 2 binds to both `0000` and `0018`.

At runtime the lookup goes the other way: the location the VM is about to execute is compared against the breakpoint table, and every breakpoint whose location list contains it counts as a hit, and its number is reported along with the stop. How many numbers one stop reports depends on how many breakpoints cover the location reached this time.

For each breakpoint the debugger keeps a record with these fields: number, key, line number (a line breakpoint records the source line, a function breakpoint records 0, so the two kinds of key never collide), a label for display, the bound location list, and a hit count, plus two fields used only for acknowledgments (the protocol's ack events for command results): the source file and the line number of the function the location belongs to.

The key decides what counts as the same breakpoint: a line breakpoint uses the normalized (file path, line number), a function breakpoint uses the function name; setting the same command again returns the original number. GDB does not merge: the same `break` run twice gets two numbers — two entries even at the same address. A location is the (function index, offset) pair described earlier, and one breakpoint can collect locations across functions and across files. The label is used for echo only and takes the name and line number of the function containing the first location, which is why the two rows in `i b` look identical. After the first stop, this example's table looks like this:

| Number | Key | Bound locations | Hits |
| --- | --- | --- | --- |
| 1 | `pair.add` (function breakpoint) | `pair.add` `0000` | 1 |
| 2 | `pair.n:2` (line breakpoint) | `pair.add` `0000`, `pair.add` `0018` | 1 |

The hit count in the table is the `hits` echoed by `i b`. The second stop changes only two things: breakpoint 2's hit count becomes 2, while its locations and key stay the same; breakpoint 1's count stays 1. Numbers increase in registration order, and a deleted number is never reused, so an old number can never suddenly point at a different breakpoint. When the location list is empty, the record is not created at all: a command like `b 1` that finds no statement is rejected outright, instead of leaving behind a breakpoint that never hits.

While the program is still stopped at `return s;`, delete breakpoint 2, then continue running.

```console
(ndb) d 2
Deleted breakpoint 2.
(ndb) c
Breakpoint 1, pair.add (pair.n:2)
```

On the second call to `add`, breakpoint 1 is still in effect, which is not easy for a debugger that uses software breakpoints: when two breakpoints share the same instruction, deleting one must first confirm whether the other is still there, otherwise restoring the original byte directly would disable the other breakpoint too (the `INT3` principle was covered in the first post). This layer of trouble is shared by every debugger that sets breakpoints by rewriting code; it is not exclusive to machine instructions: when a patched opcode is undone, the original opcode must likewise be restored. NLang's VM consults the table before executing an instruction and does not modify bytecode, so it has no such problem.

## 4. Source File Matching

The program above has only one source file, so the file name can be omitted from `b 2` — with no file name given, the source file of the currently selected stack frame is used. In a multi-file project, running the same command after switching stack frames may land the breakpoint in a different file. The three forms search different scopes; the difference lies in the level of matching:

| Command | What `ndb` searches |
| ------------ | ------------------------------------------------------------------------- |
| `b 2` | The full path of the current stack frame's source file, compared as an exact whole string after normalization (no suffix matching) |
| `b pair.n:2` | All files whose source path has `pair.n` as its last path component |
| `b pair.add` | All functions in the artifact's function table whose name matches `pair.add` exactly; names are module-qualified, so in a multi-file project you must write the form `utils.addBoth` — the bare short name matches nothing |

If the project contains both `src/pair.n` and `tests/pair.n`, `b pair.n:2` collects that line's locations in the two files into the same breakpoint: one number, a location list spanning two files, and `i b`'s location line showing only the function matched first. To debug only the former, write `b src/pair.n:2`. Directories can be omitted from the front of a path, but the last component cannot be a partial name: `b air.n:2` matches no `pair.n`.

Line breakpoints are distinguished by file path plus line number, with the path first normalized for case and path separators: `b Pair.N:2` and `b pair.n:2` land on the same breakpoint, and running `b 2` repeatedly also returns the original number. Function breakpoints are distinguished by function name. `b pair.add` and `b 2` display exactly the same file and line number, yet each still occupies its own number.

If the specified line has no executable statement, `ndb` refuses to set the breakpoint outright. For instance, line 1 contains only the function header and the left brace, so running `b 1` gives `No statement at 1.`.

## 5. How Moving a Statement to Another Line Affects Breakpoints

One last controlled experiment. Move `return s;` to line 3, keep the file named `pair.n`, recompile, set `b pair.add` and `b 2` again, and run `c` twice in a row. The results:

| How `add` is written | First stop | Second stop |
| --------- | --------------------------------- | --------------------------------- |
| Both statements on one line | `Breakpoint 1, 2`, `add(1, 2)`, before the addition | `Breakpoint 2`, `add(1, 2)`, before the return |
| Statements split across two lines | `Breakpoint 1, 2`, `add(1, 2)`, before the addition | `Breakpoint 1, 2`, `add(3, 3)`, before the addition |

Comparing the two disassemblies, the only thing that changes is the line number on the record at offset `0018`, from 2 to 3:

```text
Both statements on one line  Statements split across two lines
0000: var_local 0  ; line 2  0000: var_local 0  ; line 2
…                            …
0018: var_local 80 ; line 2  0018: var_local 80 ; line 3
```

So the records for line 2 no longer include `0018`, and breakpoint 2's location list holds only `0000`. At the second stop, the program has already entered the next call, stopping at `0000`, the start of that call; both breakpoints cover it, so both numbers were reported. The difference between the two versions lies not in the instructions, only in which records a line of source falls on.

While debugging, if you stop on the same line twice in a row, look at the call arguments and the local variables first: if the arguments changed, the function was called again; if the arguments are unchanged but some local variable has already been computed, the previous statement on this line just finished. To pin down the exact position, compare offsets or instruction addresses.

## References

- GDB manual: [Setting Breakpoints](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Set-Breaks.html), [Disabling Breakpoints](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Disabling.html)
- NLang tool manual: [ndb's `b` command and bare line-number rules](https://github.com/dliting/nlang/blob/master/docs/user_manual/zh/cli-tools/ndb.md)
- Java debugging docs: [`Method.locationsOfLine`](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/Method.html#locationsOfLine\(int\)), [`EventRequestManager.createBreakpointRequest`](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/request/EventRequestManager.html#createBreakpointRequest\(com.sun.jdi.Location\))

## Appendix: Glossary

| Term | Meaning |
|---|---|
| **breakpoint** | A marker that makes the program pause at a given source location |
| **line-number table** | One per function; maps the start of each offset range to a source line, with synthetic regions recorded as line number 0; shipped with the artifact |
| **bitmap** | A bit table, one per function, where one bit corresponds to one bytecode offset; a set bit means the offset is a statement start and reaching it requires one check for whether to pause; built only when debug hooks are installed |
| **stop point** | The statement-start location reached by one execution |
| **resolution** | Looking up the instruction locations a function name or source line corresponds to |
| **binding** | Attaching the looked-up locations to a breakpoint; one breakpoint can take several |
| **location** | A pausable point pinned down by two numbers, (function index, offset); offsets of different functions all start from 0 |
| **location list** | All locations bound to a breakpoint; if empty, the record is not created |
| **key** | The basis for deciding what counts as the same breakpoint: a line breakpoint uses the normalized (file path, line number), a function breakpoint uses the function name |
| **label** | A display name used for echo only, taken from the name and line number of the function containing the first location |
| **hit count** | How many times the breakpoint was hit and reported, i.e. the `hits` echoed by `i b` |
| **pending breakpoint** | A breakpoint whose locations cannot be found at set time, kept first, and resolved after the shared library is loaded |

The examples and descriptions in this post correspond to NLang 0.13.22.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)
* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
