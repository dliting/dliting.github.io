---
slug: debugger-impl-6-ide-communication
title: "Implementing a Debugger (Part 6): IDE–Debugger Communication"
date: 2026-12-25
series: NLang
lang: en
---

When a program hits a breakpoint, how does the IDE know which line to highlight, and where does it get the call stack and the local variables? Does the debugger send the whole program state in one message?

Below is the NLang IDE (nide) while it debugs `conc_semaphore.n`. The program is stopped on line 17 of `work`. Along the bottom, from left to right, are five execution contexts, the call stack of the selected task, and the variable `this` in the current frame.

![nide debugging conc_semaphore.n with execution context 1 selected: the call stack shows work and the variables window shows this](/assets/img/debugger-impl-6-ide-communication/debugger_ide_screenshot-en.png)

The three windows look like they update at the same instant, yet their data comes from three different queries. This post first looks at how the IDE and the debugger divide the work and how messages divide into requests, responses, and events; then a small program replays the communication from setting a breakpoint to inspecting variables; finally, it looks at how program output, user input, and debug messages can share the same pipes without interfering with one another.

## 1. The IDE and the Debug Backend

An IDE knows how to open a source file, mark line numbers, and display a variable tree. What a line of source corresponds to — which machine instruction or bytecode offset — and where the local variables live must instead be answered by a debug backend that knows the target program.

If an editor had to reimplement a layer of communication logic for every language it added, maintenance would quickly become a chore. Editors such as VS Code adopt the Debug Adapter Protocol (DAP), which standardizes the interface between the editor and the debug backend. The editor requests the call stack with DAP; the debug adapter calls the concrete debugger's or runtime's interface and reshapes the result into a list of stack frames the editor understands.

NLang's toolchain is simpler. `ndb` is NLang's command-line debugger; nide starts it as a subprocess in `--machine` mode, sends commands through the child's standard input, and reads messages from its standard output. The debugger, the virtual machine, and the program run by the virtual machine all live inside that one child process. The two ends speak NLang's own text protocol, and the debugger's diagnostics go out on standard error.

![nide sets breakpoints and starts the program through pipes; after the virtual machine pauses, ndb reports the location and then returns stack frames, variables, and contexts on request](/assets/img/debugger-impl-6-ide-communication/debugger_ide_session-en.png)

The figure shows two messages that travel in the same direction but mean different things. `bp` is the reply to a set-breakpoint request, while `stopped` is a notice the debugger sends on its own initiative when the program pauses. When the latter arrives depends on how far the program has run.

## 2. Requests, Responses, and Events

Suppose nide sends the continue command, the program first prints a log line, and only a few seconds later hits a breakpoint. The first message nide receives is program output. The previous command alone gives no way to tell what will arrive next.

DAP divides messages into requests, responses, and events. The `request_seq` in a response names the request it answers, and program output and pauses are reported through the `output` and `stopped` events. That way, even if an event arrives while a request is being processed, the client can still match each response to its request.

NLang's protocol assigns no sequence numbers to requests. nide decides by message type, then uses the request name that follows `done` to confirm which result is complete. Setting a breakpoint, for example, draws a `bp` receipt; querying the call stack returns a number of `frame` records and one `done bt`. After continue is sent, the program may print logs, pause again, or simply exit.

While waiting for these messages, the editor must still respond to the mouse and keyboard. nide starts the debugger through Qt's `QProcess`; when its standard output has data to read, Qt emits the `readyReadStandardOutput` signal, and only then does nide read and process the bytes that have arrived. Until the next batch of data arrives, the UI thread is free to handle user actions.

## 3. From Startup to Breakpoint Hit

The program below has only two call levels, which makes it easy to line every message up with the source. Save it as `demo.n`. Line 8 deliberately prints the word `stopped`, a tab, and the word `breakpoint`, to make the difference between program output and pause notices observable.

```nlang
import io;

int twice(int x) {
    return x + x;
}

int main() {
    io.write("stopped\tbreakpoint\n");
    int n = 3;
    twice(n);
    return 0;
}
```

In the same directory, compile with the compiler `ncc` by running `ncc build demo.n`, then run `ndb --machine demo.ncu`. You can now play the IDE in the terminal and send commands straight to the debugger. Below, `→` marks input and `←` a message returned by the debugger. The arrows are not typed; fields in returned messages are separated by tabs.

The commonly used commands are: `b` to set a breakpoint on a line, `run` to start the program, `c` to continue, `bt` to query the call stack, `frame` to select a stack frame, `locals` to inspect local variables, and `contexts` to list the execution contexts.

```text
← hello	2
→ b demo.n 4
← bp	1	demo.n	4	bound
→ run
← stopped	initial	0	demo.main	demo.n	8	1	1	0
→ c
← output	stopped\tbreakpoint\n
← stopped	breakpoint	1	demo.twice	demo.n	4	2	2	0
```

The 2 in `hello` is the protocol version. `b demo.n 4` asks for a breakpoint on line 4; the 1 in the `bp` receipt is the breakpoint number, and `bound` means the debugger has bound it to an executable location.

At launch, nide waits until `hello` and the receipt for every breakpoint have arrived before it sends `run`. If the program races past line 4 first, setting the breakpoint later comes too late. What it waits for is "a result for every breakpoint"; a failed bind counts as a receipt too, under `unbound`.

The first `stopped` points at line 8, with reason `initial`. This is the startup pause, taken just before the virtual machine executes the first statement of `main`. When nide receives it, it sends `c` automatically, which is why this step is normally not visible in the IDE.

The next two lines both contain the word `stopped`. The first is an `output` message: the `stopped\tbreakpoint\n` after the message type is the content the program printed. Only the second line is the breakpoint notice. Unpacking its fields in order shows what the IDE needs in order to locate the source.

| Field | Example value | Meaning |
| --- | --- | --- |
| Message type, pause reason | `stopped`, `breakpoint` | paused by hitting a breakpoint |
| Breakpoint number | `1` | matches the receipt received when the breakpoint was set |
| Function, file, line | `demo.twice`, `demo.n`, `4` | current execution location |
| Stack depth, frame count | `2`, `2` | paused at the innermost level with two frames on the stack; at a pause these two numbers are always equal |
| Execution context number | `0` | the task that hit the breakpoint |

With this notice alone the IDE can already open `demo.n` and mark line 4. Who called `twice`, and what `x` was passed in — the notice has no answer yet.

## 4. One Pause, Three Queries

After nide receives the breakpoint notice, it clears the data shown from the last pause, then requests the call stack, the local variables of the innermost stack frame, and the list of execution contexts. Now type the same commands in the terminal.

```text
→ bt
← frame	0	demo.twice	demo.n	4	0
← frame	1	demo.main	demo.n	10	0
← done	bt
→ frame 0
← done	frame
→ locals
← local	x	int	3
← done	locals
→ contexts
← context	0	runnable	0	demo.twice	demo.n	4
← done	contexts
```

Look back at the opening screenshot and the source of the three windows' data becomes clear.

| Window | Command | What it shows in `demo.n` |
| --- | --- | --- |
| Execution contexts on the left | `contexts` | only task 0, held by carrier thread 0 |
| Call stack in the middle | `bt` | `twice` stopped on line 4, its caller `main` on line 10 |
| Local variables on the right | `frame 0`, `locals` | `twice`'s parameter `x` is 3 |

The `runnable` here is the task state recorded by the scheduler: the task is not blocked waiting for a resource. At this moment the debugger is still holding it stopped at the breakpoint. The "carrier thread" in the table is the host OS thread that actually runs tasks; the `@0` in the screenshot's state column means the task is held by the carrier thread numbered 0.

The records above pair each command with its result. In real communication nide can send these commands back to back, without waiting for one group of results to finish before requesting the next.

A single query may return several records. A newline only marks the end of one message; `done bt` is what signals that the whole call stack is complete. Even when there are no local variables, the debugger still returns `done locals`. Otherwise the IDE could not tell "this frame has no variables" from "the first variable record has not arrived yet".

### Switching Stack Frames

Clicking the second line `main` in the call stack makes nide position the editor at line 10 and send the two commands below. The numbering on screen starts at 1; frame numbers in the protocol start at 0.

```text
→ frame 1
← done	frame
→ locals
← local	n	int	3
← done	locals
```

`frame 1` only changes the scope of later queries, which is why the debugger returns nothing but `done frame`. Had it sent another `frame` record as well, then following nide's logic for handling `bt` results, every click on the caller would add one more `main` to the window.

The variables window now shows `main`'s local variable `n`, while the program is still stopped on line 4 of `twice`. Switching stack frames changed the range over which variables are viewed; it did not make the function return early.

### When Stack Frames Expire

If the program were resumed now, the original frame 0 would be gone once `twice` returns. At the next pause, even if number 0 shows up again, it may belong to a different call. nide therefore queries afresh every time a new pause arrives.

DAP likewise separates pause notices from data queries. The editor first fetches stack frames with `stackTrace`, then scopes with `scopes`, and finally queries the variables inside with `variables`. For an object holding a thousand elements, the editor can wait until the user expands it before fetching the children. The stack frames and variable references belonging to this pause expire once execution resumes and cannot be carried over to the next pause.

## 5. Message Boundaries in the Pipe

The session transcripts above line up neatly one message per line, but what the pipe hands the IDE is a continuous run of bytes. A message the debugger writes in a single write may take the IDE several reads to finish, and a single read may also bring back several messages.

DAP states the byte count of the body in the message header with `Content-Length`. After reading the header, the receiver collects exactly that many bytes, then decodes the body as UTF-8 and parses it as JSON. If the body contained the two Chinese characters for "breakpoint" directly, their length would count as 6 bytes.

NLang marks the end of a message with a newline. On Windows it is actually a carriage return plus a newline, and that carriage return is dropped before decoding. Look again at the adjacent `output` and `stopped` messages from the session. In the original demo the printed word is Chinese, so its characters span several UTF-8 bytes; suppose the first read stops exactly at the second byte of one of them.

![One character's three UTF-8 bytes split across two reads; the receiver buffers the bytes and cuts whole lines into the program's output and the breakpoint notice](/assets/img/debugger-impl-6-ide-communication/debugger_ide_framing-en.png)

The character followed in the figure encodes to `E6 96 AD` in UTF-8; decoded separately, the two reads yield `E6 96` and `AD`, and neither can restore it. nide stores the bytes first and decodes only once a whole line has arrived. The simplified receive logic looks like this.

```text
buffer.append(the bytes just read)
while the buffer contains LF:
    take and remove the bytes up to and including the first LF
    decode the bytes before the LF as UTF-8, dropping a trailing CR if present
    split the fields on tab
    unescape each field, then dispatch by message type
```

Why is the newline safe to look for before decoding? Every byte of a UTF-8 multibyte character is greater than `7F`, so a newline `0A` can never appear inside one. At the same time, the debugger has already turned newlines in message bodies into the two characters `\n`. In this way every `0A` in the byte stream marks the end of a message.

The order of splitting fields and unescaping cannot be reversed either. If the `\t` in `stopped\tbreakpoint\n` were turned back into a tab character before splitting the fields, the printed word would be misread as a third field. The backslash itself must also be escaped; otherwise the two characters `\n` printed verbatim by the program could not be told apart from a real newline.

For testing, record the raw bytes the debugger returns and make a cut at each byte position in turn, handing the two halves to the parser separately. Whether the cut lands inside a Chinese character, after a backslash, or between the carriage return and the newline, the resulting message sequence should be the same.

## 6. Program Input and Session End

The other direction of the pipe has a similar problem. If the program calls `io.readLine` and the user happens to type a `c`, how does it reach the program as an ordinary character?

nide escapes the input, prepends `stdin` and a tab, and sends a data command. The debugger recognizes this prefix before trimming leading and trailing whitespace, so the indentation and trailing spaces the user typed are preserved. If the program is waiting for input, it can read the line straight away. If it has not started executing yet, or is stopped at a breakpoint, the input queues up for the next read. This data command gets no `done` reply, and it does not make the program continue from a breakpoint.

Back to `demo.n`: type `c` in the terminal and let the program run to completion. The debugger reports exit code 0.

```text
→ c
← exited	0
```

If the program were stuck in an infinite loop, never getting a chance to read debug commands, nide's "Stop Debugging" button would still work. It terminates the `ndb` child process directly, and the debugee ends along with it.

When the process exits, the pipes may still hold unprocessed pause notices. nide makes "ended" the terminal state of the session, and once in that state it ignores late events. Otherwise, just after the user finishes debugging, the editor might display a pause mark again and wait for the user to step through a process that no longer exists.

## Closing

Back to the opening debugging screen. From the pause notice the IDE learns the task and the source position, and highlights line 17 accordingly. The task list on the left, the call stack in the middle, and the variable values on the right come from the three queries issued after the pause. When the user switches stack frames, only the variables for that frame need to be queried again; the program does not take another step.

This also gives leads for troubleshooting IDE debugging problems. If the source is already positioned correctly but the variables window is empty, first check which frame the IDE has selected, then look at what `locals` returned. Receiving only `done locals` means the query ended normally and this frame returned no variables. If not even the end marker arrived, keep digging: whether the command was sent at all, whether the debugger returned `err` or `error`, and whether half a message is still sitting in the pipe.

## References

- Microsoft: [DAP overview and the debugging flow](https://microsoft.github.io/debug-adapter-protocol/overview), [the protocol specification](https://microsoft.github.io/debug-adapter-protocol/specification)
- NLang: [the debugger-side protocol definition](https://github.com/dliting/nlang/blob/v0.13.22/src/tools/ndb/MachineFrontEnd.h), [the IDE-side message handling](https://github.com/dliting/nlang/blob/v0.13.22/src/tools/nide/DebugClient.cpp), [the debug windows' data queries](https://github.com/dliting/nlang/blob/v0.13.22/src/tools/nide/MainWindowDebug.cpp)

The examples and descriptions in this post correspond to NLang 0.13.22.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
