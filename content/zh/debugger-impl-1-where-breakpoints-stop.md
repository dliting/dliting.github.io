---
slug: debugger-impl-1-where-breakpoints-stop
title: "调试器实现（一）：断点停在哪里"
date: 2026-12-09
series: 编译技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172114827
  date: 2026-12-09
---
断点让程序在指定的位置停下来，好让人查看调用栈和局部变量，确认执行到了哪一步。要让源码上的一个断点生效，调试器得先弄清两件事：这一行对应字节码的哪些偏移，程序到达这些偏移时又怎样停下。

本文结合NLang的实现，先从三条实现路线入手：改写指令、改写操作码、由解释器检查，看它们在不同运行时里如何落地；再用一段带循环的代码，把一行源码绑定多个位置的情形演示一遍；随后说明行号表怎样把源码行与字节码偏移对应起来；最后交代暂停期间能观察到什么，以及异常抛出时如何趁调用栈尚未展开停下。

## 一、断点的实现

断点可以在三个层面实现：改写目标位置上的机器指令，改写字节码操作码，或者在解释器分派每条指令时检查。前两种都改动正在执行的代码，执行到那里自然触发；第三种不改动代码，靠执行路径上的判断。

最直接的一层是机器指令。GDB在x86上设置软件断点时，把目标指令的首字节换成`INT3`（机器码`0xCC`）。处理器执行到这里触发断点异常，操作系统随即通知调试器，此时原指令尚未执行。继续运行时不能直接往下走：`0xCC`还在原处，指令指针回到该地址就会再次触发。典型做法是先恢复原字节，把指令指针调回断点地址，单步执行完原指令，再把`INT3`插回去。Windows上的CDB用`bp`设置同类断点。处理器另有一组调试寄存器，可以设置不修改代码的执行断点，但数量有限。

替换也可以发生在字节码层。HotSpot用断点操作码替换目标字节码，V8替换调试副本里的字节码，CPython的PEP 669则按需换上能报告监控事件的操作码。好处是不动机器码、只动字节码；坏处是改动往往得在安全点进行，HotSpot为此要让线程停下，而V8那条路要多占一份字节码的内存。这套机制在Java里通过JVM工具接口（JVM TI）对外提供：调试器按方法和方法内位置登记断点，经Java调试线协议（JDWP）收到断点事件，再查询暂停线程的调用栈和变量。

解释器不改动代码，而是在执行路径上检查。Lua启用行钩子后进入追踪逻辑，用指令位置查源码行，代价取决于钩子是否开启。NLang也走这条路，不改动代码，也没有单独的调试版执行循环。位置由行号表（每个函数一张，记着偏移与源码行的对应）记录，随产物发布，已经脱离指令单独放在一边；早先的实现没有这一步——`ncc`曾在每条语句前插一条记录源码行的调试指令（仓库`docs/dev/debugger_position_metadata_design.md`），位置挂在指令上，普通执行也要执行它。

还有一条相反的路：不是从源码行找执行位置，而是从执行位置查回源码行。这类对照表大多随产物一起发布：C/C++放在DWARF的`.debug_line`里，可以剥离出来单独存放；JVM放在类文件的`LineNumberTable`里，CPython放在代码对象的`co_lines()`里。查询还可能多一道映射：调试打包后的JavaScript时，Chrome DevTools借助源映射（source map）把运行位置对应回原始源码。

无论断点靠哪一种手段生效，一次命中在调试器与VM之间都走这几步：注册断点，命中后通知暂停，暂停期间查询调用栈与变量，收到继续命令后恢复执行。

![一次断点命中的控制流：调试器与VM之间的消息往返。](/assets/img/debugger-impl-1-where-breakpoints-stop/debugger_vm_control_data_flow.png)

三种手段的分歧在一点：让程序停住的那一下，代价记在谁头上——改写代码的负责恢复原样，查表的在执行路径上多付一次判断。位置最后要显示成源码行，靠的也是随产物发布的调试信息：C/C++是DWARF的行号表，NLang是每个函数一张行号表（第三节展开）。

## 二、循环头上的行断点

下面的程序里，第10行的`for`在源码中只有一行，连续按几次继续，停下的却总是这一行。用NLang的命令行调试器`ndb`实际操作一遍：程序保存为`dbg_anchor.n`，断点设在第10行。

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

用NLang编译器`ncc`编译（`ncc build dbg_anchor.n`），再用`ndb`启动程序。`ndb`启动后默认停在入口，这里就是第9行`main`的第一条语句；这时输入`b 10`设置断点，连续执行三次`c`（继续）。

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

三行输出都报告1号断点命中，位置也都显示为第10行。看上去是同一个地方停了三次，实际是同一行里三个不同的位置各命中一次，分别停在初始化、第一次条件判断和第一次更新`i`之前；这个判断要靠下一节的反汇编验证。

变量只能证明第三次：`total`已是1、`i`仍是1，说明循环体执行过一遍，更新`i`的指令还没执行。如果只想在每轮循环体开始前停一次，可以把断点设在第11行：那一行只有一条语句，编译后也只有一处执行位置。

## 三、源码行与字节码位置

一条记录就是一对（字节码偏移，源码行号），偏移是指令在函数字节码中的位置。这些记录按函数收集成表，随产物一起发布，就是行号表。一行里可以写多条语句，每条语句在字节码里各有一个起点，行号表按语句起点登记，同一行因此会出现多条记录。这不是NLang独有的约定：前文提到的DWARF行号程序用`is_stmt`标出语句的首地址，JVM的`LineNumberTable`同样允许同一行出现多条记录。

执行时还要回答“这个偏移是不是语句起点”，为此每个函数另配一张位图：行号表里每条带行号的记录，在图上对应该偏移的那一位置位。行号为0的记录是编译器生成的合成代码，不置位。别人不另存这张表：DWARF的行号记录自带一个`is_stmt`位，GDB和LLDB的行号表把这个位读进来，判断时看它；NLang把这一位摊成按偏移索引的位图，把查找换成一次数组下标。位图在运行开始时一次建好，按函数缓存；开启调试后，执行到某个偏移先看这一位；没有装调试前端（替调试器接收停止与查询请求的那一层）时，这条检查在分派循环里被编译掉，位图也不建。

上一节看到的三个停点（一次执行到达的语句起点位置），指的就是这些记录：`ndb`查到第10行有三条记录，就把三个偏移都绑定到1号断点。这三个位置每到达一次，VM都要判断一次是否暂停。

![第10行的断点绑定三个字节码位置。初始化后检查条件，条件成立时执行循环体，更新循环变量后回到条件判断。](/assets/img/debugger-impl-1-where-breakpoints-stop/debugger_model_loop_anchors.png)

位图只有一种用途：语句到达检查。帧里不存行号，只记正在执行的那个偏移；回溯和调试器视图需要行号时，拿这个偏移去行号表里查它落在哪条记录的区间里。语句起点因此成为检查点：执行到它时，调试钩子（VM留给调试器的接入点）向会话问一句这个位置该不该停。

判断分两层：行号表和位图只说明“这里有语句、行号是多少”；停不停由会话决定，它再区分这是初次暂停、命中断点，还是单步条件满足。

NLang的工具链里还有一个反汇编器`ndisasm`。用`ndisasm -func dbg_anchor.main dbg_anchor.ncu`可以看到行号表的落地：左边是十六进制偏移，行尾的`; line N`就是这张表里带行号的记录。

下面摘出的是初始化、条件判断、循环体和更新`i`的起点，最后一行是回边：

```text
000e: const_i32 1     ; line 10
001c: var_local 96    ; line 10
0036: var_local 88    ; line 11
005f: var_local 96    ; line 10
0079: jump ->001c
```

回边落到`001c`，正好是条件判断那条带`; line 10`的记录；回边自己不落在语句起点上，所以没有行号。按行号表推算，这个例子里第10行的断点共命中八次（前三次就是上一节看到的那三次）：初始化一次，条件判断四次，更新`i`三次。最后一次条件判断时`i`已经是4，求值为假，循环到此结束。

`dbg_anchor.n`第1行的`import io;`没有对应的执行位置，用`b 1`设置会得到`No statement at 1.`。GDB的做法相反：断点设在注释行上时，它把断点移到下一条有代码的行，回显里写出实际落点，如`line 4`；设置后应核对这一行。

NLang的编译器还提供`--no-debug-info`选项：用它编译，产物里所有行号记录都被剥掉，位图照建但全零（没有记录可置位），调试器无法为这部分代码绑定源码断点或按语句单步，回溯里也拿不到行号。需要裁小产物时才值得这么做。

## 四、暂停期间的状态与限制

第三节回答了“停在哪里”，剩下的是停下来之后。暂停期间能查到的是当前位置对应的源码行、当前帧的局部变量和整条调用栈；这些读取都发生在VM的执行线程上，`ndb`只通过只读接口取到。

多数调试器与被调程序分属两个进程，读一次状态要跨进程搬运；`ndb`把VM放在自己的进程里，读取在本进程内完成，中间没有搬运。命令行与IDE使用的`--machine`模式共用同一套调试会话，区别只在输出面向人还是面向IDE解析。

在调试会话控制的范围内，读取面对的是一个已经停住的现场：命中断点的那一个执行上下文（一段独立的执行流）原地停住，打开停止窗口，也就是停住到恢复执行之间的这段时间；调度器随即合上分派门，其余执行上下文不再开始新的分派，已经在执行的跑到自己的下一个断点或让出调度为止；停住的那一个不会再前进。all-stop的调试器要先让所有线程停在同一时刻，才能保证一次读到的快照相互一致；只停命中的那一个、让其余线程继续跑，能把停机范围压到最小，代价是读到的现场只代表那一刻。NLang选的是后一种。

暂停期间能不能执行被调程序的代码，各家做法不同。GDB的`call`和`print f()`允许在暂停期间调用被调程序（被调试的那个程序，GDB文档里称inferior）的函数，代价与限制后续的文章会细讲。NLang选择禁止，要守住的是“从原处恢复”这条边界：读取期间不执行被调程序的NLang代码，不在NLang堆上分配对象，也不把C++异常传回VM的执行循环。

## 五、异常抛出时暂停

断点和单步都发生在正常执行路径上，异常是另一条路径。设想程序读入一行文本，转成整数时抛出了异常，调用方在`catch`里处理。如果断点只设在`catch`里，停下时那个函数的栈帧已经被移除，调试器看不到当时处理的输入。在异常抛出时暂停，就能趁调用栈还没展开，检查这一帧和它的调用者——输入还留在这个帧的局部变量中。

这类“在异常抛出时停下”的断点在调试器里通常叫异常断点（catchpoint）：GDB的`catch throw`、WinDbg的`sxe eh`、LLDB的`breakpoint set -E`属于同一类机制，NLang的`catch on`是它的对应物（`ndb`的`catch`命令，0.13.22版的`help`可查）。

在`ndb`初次暂停时输入`catch on`，再用`c`继续。程序运行时抛出的异常，即使最终会被`catch`接住，调试器也会先在抛出点暂停，此时可以用`bt`查看调用栈、用`info locals`查看当前帧的局部变量，再让异常继续传播。

用GDB调试C++程序时，`catch throw`有时先落在运行库的抛出代码上；此时用`bt`向上看，就能找到真正抛出的那一帧。

这一篇讲的是三件事：一行源码可以对应多个可暂停的位置，断点可以在指令、操作码和执行路径三个层面实现，而NLang在暂停期间不执行被调程序的代码。异常抛出时的暂停，是同一套位置与判断换到另一条路径上的结果。GDB把它单列一类：捕获点是独立的断点类型，`catch`和`break`分两套命令；NLang没有单列，`catch on`只是把异常断点打开，异常走到抛出点时借的是同一个停点判断。断点怎么落到具体位置、停住之后能查到什么，后续的文章会接着讲。

## 参考

- GDB手册：[设置断点](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Set-Breaks.html)、[捕获点](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Set-Catchpoints.html)、[调试优化代码](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Optimized-Code.html)
- GDB内部文档：[软件断点的实现](https://www.sourceware.org/gdb/5/onlinedocs/gdbint.pdf#page=5)
- Intel软件开发手册：[断点异常`#BP`](https://cdrdv2-public.intel.com/835781/325462-sdm-vol-1-2abcd-3abcd-4.pdf#page=3307)
- DWARF 5标准：[行号程序（§6.2）](https://dwarfstd.org/doc/DWARF5.pdf)
- Microsoft调试器文档：[`bp`软件断点](https://learn.microsoft.com/en-us/windows-hardware/drivers/debuggercmds/bp--bu--bm--set-breakpoint-)、[异常与事件的控制（`sxe`）](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/controlling-exceptions-and-events)
- OpenJDK HotSpot：[断点操作码的设置与还原](https://code.googlesource.com/edge/openjdk/+/master/hotspot/src/share/vm/oops/method.cpp)、[CPython PEP 669](https://peps.python.org/pep-0669/)、[CPython PEP 626行号](https://peps.python.org/pep-0626/)、[Lua 5.4调试钩子](https://www.lua.org/source/5.4/ldebug.c.html)
- Java调试文档：[架构与断点事件流程](https://docs.oracle.com/en/java/javase/21/docs/specs/jpda/jpda.html)、[JVM TI](https://docs.oracle.com/en/java/javase/21/docs/specs/jvmti.html)、[JDWP](https://docs.oracle.com/en/java/javase/21/docs/specs/jdwp/jdwp-spec.html)
- LLDB文档：[断点命令（含与GDB的对照）](https://lldb.llvm.org/use/map.html)
- Chrome与V8文档：[DevTools调试协议](https://chromedevtools.github.io/devtools-protocol/tot/Debugger/)、[V8断点实现](https://chromium.googlesource.com/v8/v8/+/refs/heads/main/src/debug/debug.cc)、[源映射](https://developer.chrome.com/docs/devtools/javascript/source-maps)
- NLang工具手册：[ndb](https://github.com/dliting/nlang/blob/master/docs/user_manual/zh/cli-tools/ndb.md)、[ncc](https://github.com/dliting/nlang/blob/master/docs/user_manual/zh/cli-tools/ncc.md)、[ndisasm](https://github.com/dliting/nlang/blob/master/docs/user_manual/zh/cli-tools/ndisasm.md)

## 附录：术语表

| 术语 | 含义 |
|---|---|
| 断点 | 让程序在指定源码位置暂停的标记；设点时由调试器查行号表，落成一个或多个位置 |
| 字节码偏移 | 指令在函数字节码里的位置，从0开始 |
| 行号表 | 每个函数一张，给出偏移区间的起点与源码行的对应，合成区域记行号0；随产物发布 |
| 语句起点 | 一条语句在字节码里的首偏移；行号表按语句起点登记，一行里有多条语句就出现多条记录 |
| 位图 | 每个函数一张的位表，一位对应一个字节码偏移，置1表示该偏移是语句起点、执行到那里要问一次是否暂停；只在装调试钩子时建 |
| 停点 | 一次执行到达的语句起点位置 |
| 前端 | 装进VM、实现停止回调、替调试器接收停止与查询请求的那一层 |
| 调试钩子 | VM留给调试器的接入点：装上后，执行到语句起点会回调调试器；不装，这条检查在分派循环里被编译掉，位图也不建 |
| 被调程序 | 正在被调试的那个程序，GDB文档里称inferior |
| 停住 | 一个上下文执行到某个位置停下、把现场交给调试器的那一次；停下期间它的调用栈与局部变量不再变化 |
| 执行上下文 | 一段独立的执行流，由调度器派给一条线程运行 |
| 停止窗口 | 某个上下文停住后，调试器把这一次停住呈现给用户的那段独占期：从它停下起，到用户下达恢复命令止；同一时刻只呈现一次，后来的命中者排队等它结束 |
| 分派门 | 停止窗口开着期间，调度器对新分派合上的闸：不再把上下文派给载体执行，正在载体上跑的不被召回，所有窗口都关上才重新放行 |
| 异常断点（catchpoint） | 在异常抛出时暂停的断点，此时调用栈尚未展开 |

文中示例与描述对应NLang 0.13.22。

仓库地址：[github.com/dliting/nlang](https://github.com/dliting/nlang)

版本下载：[github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
