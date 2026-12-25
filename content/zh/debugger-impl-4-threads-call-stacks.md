---
slug: debugger-impl-4-threads-call-stacks
title: "调试器实现（四）：并发调试中的线程与调用栈"
date: 2026-12-22
series: 编译技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172875716
  date: 2026-12-22
---
两个线程停在同一个函数里，为什么切换线程后，调试器显示的调用路径却不同？

本文介绍调试器如何还原并发程序中的调用栈。先结合C++代码和x64汇编，看看调试器怎样从返回地址找到调用者，再以NLang虚拟机为例，说明任务挂起或切换线程后，调试器去哪里找它的栈帧。最后通过两次调试实验，演示如何结合调用栈和调度状态判断任务是否仍在等待。

## 一、线程的执行现场

下面的C++程序用两个线程分别解析和复制文件。两个线程都用`readBlock`把数据读入各自的缓冲区。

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

假设暂停程序时，两个线程恰好都在`readBlock`里。在GDB中执行`thread apply all bt`可以查看所有线程的调用栈。为了方便比较，下面把两个线程的前两行回溯结果并排列出。

```text
Thread 2             Thread 3
#0  readBlock()      #0  readBlock()
#1  parse()          #1  copyFile()
```

每一行代表一次尚未返回的函数调用。两个线程的`#0`都是`readBlock`，到了`#1`才看出区别。2号线程从`parse`调用了`readBlock`，3号线程则从`copyFile`调用了它。调试器能区分这两次调用，靠的是各自栈上保存的返回地址。

同一进程中的线程可以执行同一份机器码，但每个原生线程都有自己的栈。函数调用时，程序会在栈上保存返回地址，也可能保存局部变量和部分寄存器的值。一次函数调用在栈上占用的这段空间称为**栈帧**。函数返回时，程序就可以释放这一帧，接着执行调用者的代码。

要找到当前这次调用，先看x86-64处理器的两个寄存器。指令指针`RIP`告诉调试器线程停在了哪条指令上，栈指针`RSP`则给出当前栈顶的内存地址。上例中，两个线程的`RIP`可以完全相同，`RSP`却分别指向各自的栈。

操作系统把处理器从一个线程切换到另一个线程时，会保存原线程恢复执行所需的寄存器状态。栈中的数据还留在内存里，通常不用整栈复制。等原线程再次运行，恢复`RSP`等寄存器，就能接着使用原来的栈。

在GDB默认的全停模式下，一个线程命中断点，其他线程也会暂停。这时用`info threads`查看线程编号，再执行`thread 2`和`bt`，GDB就会从2号线程的寄存器和栈内存开始回溯。选中另一个线程只会改变调试器查看的执行现场，两个线程都还停在原处。

## 二、从返回地址还原调用栈

知道了栈顶的位置，能直接读出返回地址吗？这取决于`readBlock`进入函数后又用了多少栈空间。

下面以Windows x64为例，用两段简化的汇编说明。假定编译器保留了这次函数调用，`readBlock`进入函数时只分配40字节的栈空间，没有另外压入寄存器。

```asm
; parse 中的两条调用指令，省略其余代码
    call readBlock
    call decode        ; readBlock 返回后从这里继续
```

```asm
; readBlock 的函数体
readBlock:
    sub  rsp, 28h      ; 分配 40 字节
    ; ... 读取数据，假设线程在这里暂停 ...
    add  rsp, 28h      ; 释放这 40 字节
    ret                ; 取出返回地址，回到 parse
```

执行`call`时，处理器会先把下一条指令的地址压栈，再跳到被调用的函数。这里的下一条指令恰好是`call decode`。

x86-64的栈向低地址增长，所以分配空间用减法，释放空间用加法。汇编里的`28h`和C++里的`0x28`写法不同，都表示十进制的40。假设调用前`RSP`为`0x1030`，沿着指令执行的顺序，就能算出每一步的栈顶地址。

| 执行的指令 | 执行后的`RSP` | 发生了什么 |
| --- | --- | --- |
| `call readBlock` | `0x1028` | 压入8字节的返回地址，转入`readBlock` |
| `sub rsp, 28h` | `0x1000` | 留出40字节，随后在函数体内暂停 |
| `add rsp, 28h` | `0x1028` | 恢复执行后释放这40字节 |
| `ret` | `0x1030` | 弹出返回地址，回到`call decode` |

假设线程在第二步之后暂停，`add`和`ret`都还没有执行。为了显示`#1 parse`，调试器在寄存器副本上模拟这两步的效果。整个过程不需要让线程恢复运行。

![从栈顶0x1000向高地址跳过40字节，读取0x1028处的返回地址，再越过8字节还原调用前的栈指针](/assets/img/debugger-impl-4-threads-call-stacks/debugger_x64_unwind.png)

调试器先给`0x1000`加上`0x28`，得到`0x1028`。**`0x1028`是返回地址在栈中的存放位置**，从这里读出的8字节才是`parse`中`call decode`这条指令的地址。再越过这8字节，就得到了`parse`调用前的栈指针`0x1030`。

有了调用者的指令地址和栈指针，调试器就可以继续往外找。这样逐帧恢复调用者执行现场的过程称为**栈展开**（stack unwinding）。

### 展开信息

看过汇编，很容易知道要跳过40字节。调试器遇到一个陌生的函数，怎么知道该跳过多少？

有些函数会选定栈帧中的一个固定位置，把它的地址保存在寄存器里。这个地址称为**帧指针**。如果每次调用都按约定把上一帧的帧指针也保存在栈上，调试器就可以沿着这条链回溯。不过，编译器可以省略帧指针，调试器还需要其他依据。

在Windows x64上，调试器可以用`GetThreadContext`取得已暂停线程的寄存器状态。对于上例这样的函数，它可以根据`RIP`在`.pdata`中查找函数表项，从而找到通常保存在`.xdata`中的展开信息。编译器在这里记录了函数开头如何调整栈指针、保存了哪些寄存器，还记录了每一步在哪个位置完成。

为什么连位置都要记？如果断点恰好设在`sub rsp, 28h`这条指令上，指令还没执行，`RSP`仍是`0x1028`。此时栈顶就存着返回地址，再跳过40字节反倒会读错。

展开信息帮助调试器找回地址，符号和行号信息再把地址对应到函数名和源码行。这也解释了为什么有时调试器能列出一串返回地址，却显示不出对应的源码。

## 三、任务离开线程以后

前面两个工作线程各自处理一个文件，选中线程就找到了对应的调用栈。假如一个服务只用了十几个操作系统线程，却有几万个任务在等待网络数据，把这十几条栈全部展开，能找到每个任务停在哪儿吗？

以Java虚拟线程为例。假设`readBlock`在等网络数据，运行时可以把虚拟线程从负责执行它的操作系统线程上卸载。后者称为**载体线程**，它随后就能去处理另一个请求。等数据到达，原来的虚拟线程可能在另一条载体线程上从`readBlock`继续执行。Go运行时也为每个活着的goroutine维护自己的用户栈，调度器可以把它交给不同的操作系统线程执行。

同一个任务可以换线程，同一条线程也可以先后执行不同的任务。只记住载体线程的编号，下次暂停时看到的可能已经是另一个请求的调用栈。

NLang为每个任务维护一个**执行上下文**，记录任务的编号、状态以及挂起时保存的栈帧。NLang的命令行调试器`ndb`，它的`threads`命令列出的就是这些执行上下文。即使任务暂时没有载体，调试器仍能按编号找到它。

## 四、虚拟机里的调用栈

把开头的`parse`和`readBlock`改写成脚本，交给虚拟机解释执行。此时用原生调试器查看载体线程的栈，可能只看到解释器在循环执行字节码。脚本里的函数调用又保存在哪里？

在NLang中，解释器执行一次脚本函数调用，就往自己的工作栈里压入一条`CallFrame`记录，函数返回时再把它弹出。这组栈下称求值栈。用伪代码表示，调试器关心的主要是以下几个字段。

```text
CallFrame {
    func       // 这次调用的是哪个函数
    opPc       // 执行到了函数里的哪条字节码
    localsBuf  // 这次调用的局部变量存储区
}
```

假设某个任务中的`main`直接调用`parse`，`parse`又调用`readBlock`。这时栈帧数组从头到尾依次是`main`、`parse`、`readBlock`。调试器从数组末尾往前读，就能列出`#0 readBlock`、`#1 parse`和`#2 main`。原生调试器需要从返回地址推算的调用关系，在这里已经由数组顺序记录下来了。

要显示源码行号，虚拟机再用每帧的`opPc`查询该函数的行号表（函数字节码偏移与源码行的对照）。即使`parse`正在等待`readBlock`返回，也能从`parse`自己的帧里查到发起调用的那一行。

### 栈帧的移交

任务运行时，这组帧保存在载体线程的求值栈中。以`thread.join`为例，调用它的任务要等另一个任务结束才能继续。如果对方还没结束，虚拟机就把等待方的栈帧移回它的执行上下文，让载体去运行其他任务。等它恢复运行，接手的载体再取回这些帧。

![任务挂起时交还栈帧，恢复时取回。ndb根据所选上下文查找当前载体或已保存的栈帧，不能直接读取其他载体的活动栈](/assets/img/debugger-impl-4-threads-call-stacks/debugger_vm_stack_lookup.png)

在`ndb`中执行`t 2`，调试器会选中2号上下文和它的第0帧。随后执行`bt`，调试器先查询帧数，再逐帧读取。读哪一份数据，取决于此刻谁持有这组帧。

- 如果任务刚在当前载体上命中断点，就读这条载体的求值栈。
- 如果任务已经交还栈帧，就读执行上下文中保存的帧数组。
- 如果任务仍由另一条载体执行，当前查询就不能直接读取它的活动栈。这时`threads`能列出任务，`bt`却可能没有可显示的帧。

最后一种情况容易让人困惑。既然虚拟机知道任务在哪条载体上运行，直接去读那条载体的求值栈，会出什么问题？

## 五、读栈时的并发问题

仍以`main`调用`parse`、`parse`调用`readBlock`为例。假设调试器读栈时，另一条载体还在执行这个任务。调试器刚读出`#0`是`readBlock`，这个函数就返回了。原来的`parse`变成`#0`，`main`变成`#1`。如果调试器接着读`#1`，拼出的结果就成了`main`直接调用`readBlock`。两次读取各自都正确，合起来却是一条从未存在过的调用链。

给每次读取加锁，能解决这个问题吗？NLang用同一把锁协调栈帧查询和移交，保证一次查询不会读到只移交了一半的栈。但查完一帧，锁就释放了，下一次查询时栈可能已经变了。

在多载体环境下，断点命中后，调度器会暂停分派新任务，已经在其他载体上的任务仍可能继续执行。这就是调试器限制跨载体读栈的原因。

Java调试接口也给栈帧规定了有效期。调用`ThreadReference.frames()`时，目标线程必须已经挂起。线程一旦恢复执行，先前拿到的`StackFrame`对象就会失效。即使随后又停在同一行，也需要重新取帧。

### 唤醒早于栈帧移交

栈帧移交到一半时，调度器也不能贸然让任务恢复运行。假设任务A执行`join(B)`，调度器登记了A正在等待B，原载体还在把A的栈帧移回执行上下文。就在这时，另一条载体上的B结束了。

调度器通常把可以运行的任务放进就绪队列，供空闲的载体取走。如果B一结束就把A放进队列，空闲载体可能取到一个还没有完整调用栈的任务。可如果忽略这次唤醒，已经结束的B也不会再通知A一次。

NLang用任务状态记录等待条件是否已经满足，用内部布尔变量`framesParked`记录栈帧是否已经交还。交还栈帧和唤醒任务的代码都会在同一把锁下检查这两个条件，由后完成的一方把A放回队列。

| 先发生的事件 | 后发生的事件 | 谁把A放回就绪队列 |
| --- | --- | --- |
| A交还栈帧，仍在等待B | B结束，发现A的帧已就位 | 唤醒A的代码 |
| B结束，把A标为`runnable`，帧尚未就位 | A交还栈帧，发现等待已解除 | 完成栈帧移交的代码 |

在第二种顺序下，A有一段时间已经是`runnable`，却还没进入就绪队列。即使A随后进了队列，也要等载体选中它，才能从`join`处继续执行。

## 六、从调用栈还原等待关系

如果调用栈显示程序停在`join`这一行，能断定它还在等待吗？用下面的程序做两次实验，只改动两行代码的顺序。

`main`通过`thread.spawn`启动两个工作任务`a`和`b`，然后依次调用`thread.join`等待它们结束。这和开头C++代码中两次调用`join`的用意相同。NLang 0.13.22的`ndb`使用一条载体线程，主任务先交还栈帧，工作任务才有机会运行，对应上表中的第一种顺序。

把程序保存为`sample.n`，用编译器`ncc`编成`sample.ncu`，再用`ndb`加载它启动调试。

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

输入`b 4`在第4行设一个断点，输入`c`继续。第一次命中时，查看任务列表和当前调用栈。

```console
(ndb) threads
  0  parked-join  sample.main (sample.n:18)
* 1  runnable@0  sample.increment (sample.n:4)
  2  runnable  run (sample.n:0)
(ndb) bt
#0  sample.increment (sample.n:4)
#1  run (sample.n:10)
```

`*`表示调试器选中了1号任务`a`，`@0`表示0号载体仍持有它的栈帧。`runnable`是调度器记录的状态，任务没有因等待资源而阻塞，此刻它停在调试断点上；`parked-join`则表示任务因`join`挂起，正在等另一个任务结束。

`bt`列出了`increment`和调用它的`run`。创建任务的`main`去哪儿了？`thread.spawn`为`run`创建了独立的执行上下文。`main`与`run`之间是任务创建关系，`run`与`increment`之间才是同一条栈上的函数调用关系。

切换到0号上下文，就能找到`main`自己的栈。

```console
(ndb) t 0
* 0  parked-join  sample.main (sample.n:18)
(ndb) bt
#0  sample.main (sample.n:18)
```

此时`main`在第18行等待`a`。2号任务`b`也已经有了`run`的入口帧，位置显示为`sample.n:0`，因为它还没开始执行。切换查询目标没有唤醒`main`，也没有让`b`开始运行。

再输入一次`c`。第二次命中同一个断点时，`threads`显示的内容变了。

```console
(ndb) threads
  0  runnable  sample.main (sample.n:18)
  1  finished
* 2  runnable@0  sample.increment (sample.n:4)
```

这次运行`increment`的是`b`。`a`已经结束，调度器把`main`放回了就绪队列。由于`b`排在`main`前面，载体先运行了`b`。`main`还没执行下一条指令，所以它的栈顶仍指向第18行。

此时执行`t 0`和`bt`，记下`main`的状态和栈顶。然后交换第18、19行的两次`join`，重新编译并重复实验。在`b`命中断点时，用同样的命令查看`main`。两次实验得到的栈顶完全一样，任务状态却不同。

| 第18行的代码 | `main`的栈顶 | `main`的状态 |
| --- | --- | --- |
| `thread.join(a);` | `#0  sample.main (sample.n:18)` | `runnable`，等候分派 |
| `thread.join(b);` | `#0  sample.main (sample.n:18)` | `parked-join`，仍在等待`b` |

交换顺序后，`main`先等的是`b`，而`b`此刻还停在`increment`里。仅凭第18行这个位置，无法区分“还在等”和“等到了，尚未继续执行”。

## 小结

开头的两个线程执行的是同一段读文件的代码，各自的栈却保存着不同的返回地址。沿着它们回溯，调试器就能分别找到`parse`和`copyFile`。在NLang中，任务即使换了载体线程，调用链也不会因此改变。调试器按任务编号找到它的栈帧，就能还原这条调用链。

调用栈告诉我们程序执行到了哪里，调度状态则能说明它能否继续执行。排查`join`处的停顿时，如果调用者仍在等待，就根据`join`的参数找到目标任务，查看它的调用栈。如果调用者已经就绪，就该查它为什么还没被调度。

## 参考

- [Windows线程与上下文切换](https://learn.microsoft.com/en-us/windows/win32/procthread/context-switches)、[GetThreadContext](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getthreadcontext)与[x64栈的使用](https://learn.microsoft.com/en-us/cpp/build/stack-usage?view=msvc-170)
- [Windows x64的展开信息](https://learn.microsoft.com/en-us/cpp/build/exception-handling-x64?view=msvc-170)与[StackWalk64](https://learn.microsoft.com/en-us/windows/win32/api/dbghelp/nf-dbghelp-stackwalk64)
- [GDB的调用栈回溯](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Backtrace.html)与[线程暂停模式](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Thread-Stops.html)
- [Java虚拟线程与载体线程](https://docs.oracle.com/en/java/javase/21/core/virtual-threads.html)、[ThreadReference.frames()](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/ThreadReference.html#frames())与[StackFrame的有效期](https://docs.oracle.com/en/java/javase/21/docs/api/jdk.jdi/com/sun/jdi/StackFrame.html)
- [Go运行时中的goroutine与用户栈](https://go.dev/src/runtime/HACKING)
- NLang 0.13.22的[栈帧查询](https://github.com/dliting/nlang/blob/v0.13.22/src/vm/VmExecutorDebug.cpp)、[栈帧移交](https://github.com/dliting/nlang/blob/v0.13.22/src/vm/VmScheduler.cpp)与[等待者唤醒](https://github.com/dliting/nlang/blob/v0.13.22/src/vm/VmSchedulerJoin.cpp)

- [调试器实现（一）：断点停在哪里](https://blog.csdn.net/DLite/article/details/172114827)
- [调试器实现（二）：断点的解析与绑定](https://blog.csdn.net/DLite/article/details/172712334)
- [调试器实现（三）：断点处的变量检查](https://blog.csdn.net/DLite/article/details/172766867)
- [并发语言实现（一）：并发模型的选择](https://blog.csdn.net/DLite/article/details/169451720)
- [并发语言实现（二）：锁与原子操作](https://blog.csdn.net/DLite/article/details/169552814)
- [并发语言实现（三）：通道](https://blog.csdn.net/DLite/article/details/169618102)
- [并发语言实现（四）：Future/Promise与多路等待](https://blog.csdn.net/DLite/article/details/169735225)
- [并发语言实现（五）：定时器与调度器](https://blog.csdn.net/DLite/article/details/169837599)
- [并发语言实现（六）：GC与多核](https://blog.csdn.net/DLite/article/details/169937936)
- [并发语言实现（七）：并发与本地调用](https://blog.csdn.net/DLite/article/details/170124784)
- [并发语言实现（八）：并发与嵌入语言](https://blog.csdn.net/DLite/article/details/170183969)

## 附录：术语表

| 术语 | 含义 |
|---|---|
| 栈帧 | 一次函数调用在栈上占用的空间，保存返回地址、局部变量和部分寄存器的值；函数返回时释放 |
| 返回地址 | `call`指令压栈的下一条指令地址，被调函数返回后从这里继续执行 |
| 栈指针（RSP） | 指向当前栈顶的寄存器；分配栈空间时减小，释放时增大 |
| 指令指针（RIP） | 指向当前待执行指令的寄存器，调试器据此判断线程停在哪里 |
| 栈展开（stack unwinding） | 逐帧恢复调用者执行现场、还原整条调用链的过程 |
| 展开信息 | 编译器写进`.xdata`、由`.pdata`索引的记录，说明函数开头怎样调整栈指针、保存了哪些寄存器，以及每一步发生在函数里的哪个位置 |
| 帧指针 | 栈帧中约定用来保存上一帧帧指针的固定位置；编译器可以省略，此时调试器要靠展开信息 |
| 载体线程 | 实际执行任务的宿主操作系统线程；任务挂起后可以换一条载体继续执行 |
| 执行上下文 | NLang的调度单位，记录任务编号、状态，以及任务不运行时保存的栈帧；暂时没有载体的任务也按编号存在 |
| 求值栈 | 解释器执行字节码时的工作栈，运行中这组`CallFrame`就放在这里 |
| `CallFrame` | 一次脚本函数调用的记录，含被调函数、`opPc`（执行到函数里的哪条字节码）和`localsBuf`（这次调用的局部变量存储区） |
| 栈帧移交 | 任务挂起时把`CallFrame`从载体的求值栈移回执行上下文，恢复运行时再由新载体取回 |
| 任务状态 | 调度器记录的任务处境：`runnable`可运行，`parked-join`因`join`挂起，`finished`已结束 |
| 就绪队列 | 已具备运行条件、等待空闲载体取走的任务队列 |
| `framesParked` | 标记任务栈帧是否已交还执行上下文的内部布尔变量，与任务状态在同一把锁下检查 |
| 行号表 | 每个函数一张，给出字节码偏移与源码行的对应；`bt`显示源码行时用帧里的`opPc`查它 |
| `ndb` | NLang的命令行调试器 |

文中示例与描述对应NLang 0.13.22。

仓库地址：[github.com/dliting/nlang](https://github.com/dliting/nlang)

版本下载：[github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
