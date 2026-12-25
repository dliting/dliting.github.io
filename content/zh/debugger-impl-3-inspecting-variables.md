---
slug: debugger-impl-3-inspecting-variables
title: "调试器实现（三）：断点处的变量检查"
date: 2026-12-20
series: 编译技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172766867
  date: 2026-12-20
---
在GDB里执行`print cache.value`，缓存是空的。接着执行`print cache.get()`，再看`cache.value`，里面却有了数据。还没按过“继续”，缓存是谁填的？

如果`get()`在缓存未命中时会从数据库加载数据并写回缓存，那么第二条命令就足以改变现场。两条命令都以`print`开头，一条读取字段，另一条却让被调程序执行了一次函数调用。

## 一、调试器里的函数调用

GDB默认允许调用被调程序中的函数。排查这类问题时，可以先执行`set may-call-functions off`。之后再尝试调用`cache.get()`，GDB就会拒绝。这个开关只限制函数调用，仍然可以用赋值表达式修改变量。

在多线程程序里，即使方法只读数据，也可能让调试器一直等下去。假设Java程序的线程A命中了断点，线程B也随之暂停，此时B正持有一把锁。此时调试器让A调用某个对象的`toString()`来显示它的内容，而这个方法恰好需要B持有的锁。如果只恢复A，A就会一直等待暂停中的B释放锁。

Java的调试通信协议（Java Debug Wire Protocol，JDWP）考虑到了这种死锁。调试器通过`ObjectReference.InvokeMethod`调用方法时，执行该方法的线程必须因调试事件而挂起。默认情况下，虚拟机会对因调试事件或命令而挂起的所有线程各执行一次恢复操作，让其他线程也有机会释放锁。如果某个线程被挂起了多次，一次恢复还不足以让它运行。调用结束后，虚拟机再挂起所有线程。

调试器也可以指定`INVOKE_SINGLE_THREADED`只恢复目标线程，但这样就可能发生前面所说的死锁。

排查并发问题时，如果IDE的变量窗口会自动调用`toString()`，可以暂时关闭这项功能，直接查看字段。

## 二、变量何时可见

直接查看字段也有个前提。调试器得知道变量存放在哪里，里面的值又该怎样解释。用NLang的命令行调试器`ndb`可以观察到这两个步骤。

把下面的程序保存为`dbg_shallow.n`。局部变量`it`引用一个`Item`对象，它的`loc`字段又引用一个`Point`对象。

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

执行`ncc build dbg_shallow.n`编译，再用`ndb dbg_shallow.ncu`启动调试。程序会停在`main`的第一条语句前。先查看`it`和`nums`。

```console
Stopped: dbg_shallow.main (dbg_shallow.n:14)
(ndb) p it
it = null
(ndb) p nums
No local 'nums' in frame 0.
```

两个变量都还没有初始化，为什么一个是`null`，另一个却查不到？

进入`main`时，虚拟机已经在栈帧里为两个变量预留了存储空间。每个变量都有对应的存储单元，通常称为槽位。`ndb`还会根据当前指令位置判断执行是否已到达变量的声明语句。第14行正要初始化`it`，它已经可见，槽位里仍是空引用。`nums`要到第15行才可见。

接着在第17行设置断点。执行到`io.print`之前，三个局部变量都已经初始化。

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

## 三、从变量名到堆对象

`p it`能显示`name`和`loc`，说明调试器已经找到了堆里的`Item`对象。它是怎样从变量名找到这个对象的？

用`ndisasm -func dbg_shallow.main dbg_shallow.ncu`查看反汇编。下面摘出两条访问`it`的指令。

```text
0043: assign 80
00b8: var_local 80 ; line 17
```

左边的`0043`和`00b8`是两条指令在函数字节码中的偏移，用十六进制表示。右边的`80`是十进制数，表示从当前栈帧的局部变量区起始地址算起的字节偏移。`assign`把对象引用写入这个槽位，第17行的`var_local`正要从这里读出引用。

![局部变量it位于栈帧局部变量区的偏移80处，保存着指向堆中Item对象的引用。](/assets/img/debugger-impl-3-inspecting-variables/debugger_freeze_locals.png)

调试器不必执行`var_local`就能取得这个引用。编译器为`it`记录了名字、类型和存储偏移，调试器据此读取当前栈帧，再按`Item`的字段布局显示对象。即使下一条指令根本用不到`it`，照样能查到它。递归调用时，每次调用都有自己的栈帧，同一个偏移也就能对应不同的值。

在经过优化的原生程序里，同一个变量可能先保存在寄存器中，随后被写回栈上。DWARF调试信息可以用**位置列表**为不同的指令地址范围分别描述取值方法。如果程序停在某个地址，而调试信息不足以还原此处的变量值，GDB就可能显示`<optimized out>`。即使变量仍在源码的作用域内，调试器也未必能读到它。

### 字段的读取与显示

示例里还有个看似矛盾的现象。`p it`列出了`loc`，`p it.loc`却说找不到这个变量。

原因在于`ndb`的`p`命令只接受局部变量名。它会在当前栈帧里查找名为`it.loc`的变量，不会把点号解析成字段访问操作。

`ndb`只展开一层对象字段，遇到嵌套对象就显示类型名，所以只能看到`<Point>`。这样做可以控制输出量。想象一个双向链表，如果每次打印节点都递归展开`prev`和`next`，沿着`next.prev`马上就会回到原来的节点。

只读检查同样可以支持逐层展开。比如IDE可以等用户展开`loc`时，再沿着对象引用去读`x`和`y`，全程都不需要调用对象的方法。当前版本的`ndb`只提供第一层预览。

## 四、只读检查的实现

`ndb`和NLang虚拟机运行在同一进程里。程序命中断点后，调试会话通过`OnStopped`通知前端，再调用`WaitUntilResume`等待恢复执行。只有在这段暂停期间，前端才能通过只读接口查询调用栈和变量。

在这个接口中，前端代码运行在虚拟机的执行线程上，需要遵守三项约束。

- **不执行NLang代码。** 显示对象时直接读取字段，避免调用`toString()`引起状态变化，甚至再次命中断点。
- **不在NLang堆上分配对象。** 垃圾回收器已经把当前线程视为暂停状态，随时可能开始扫描堆。调试器需要拼接显示文本时，可以在C++侧分配缓冲区。
- **不让C++异常越过回调边界。** 异常若沿调用栈向外传播，就可能跳过恢复执行前的清理步骤。

## 五、暂停线程与垃圾回收

把前面的单线程示例放到一个有两条工作线程的程序里。线程A在第17行命中断点，线程B仍在运行，随后触发了一次需要暂停所有执行线程的垃圾回收（GC）。

通常，虚拟机要等各执行线程到达安全点，确认它们不会继续修改堆，才能开始回收。如果A停在调试器里等用户输入，GC又在等A执行到下一个安全点，那么只要用户不按“继续”，B也无法从这次回收中返回。

这里要区分GC的两个阶段。**同步时，GC无需等待已经暂停的A。扫描根引用时，GC仍须检查A的栈。**

![线程A暂停后，GC只需等待仍在运行的B到达安全点。扫描A的栈时，GC从局部变量it出发，经过Item的loc字段找到Point对象。](/assets/img/debugger-impl-3-inspecting-variables/debugger_freeze_gc.png)

A进入调试暂停状态时，虚拟机就将它从GC需要等待的线程中移除。如果已有一次GC正在等待，A这次退出也算到达了安全点。若它恰好是最后一个到达的线程，就先完成这次回收，再等待调试命令。当用户要求继续执行时，A要先重新加入GC同步。如果回收正在进行，A必须等它结束才能继续执行。

与此同时，A的栈帧仍然留在原工作线程上。栈中保存的对象引用是GC追踪存活对象的起点，称为**GC根**。在这个例子里，回收器从局部变量`it`找到`Item`，再沿着`loc`找到`Point`。即使这两个对象没有其他引用，它们也必须保留下来。调试器只显示一层，回收器却要沿着引用继续追踪。

### 临时引用与GC根

有些引用在源码中连名字都没有，GC也不能漏掉。假设求值顺序是从左到右，程序正在计算`f(g(), h())`。`g()`刚返回一个新对象，`h()`又触发了GC。此时`f`还没开始执行，源码里也没有局部变量接收`g()`的结果。如果回收器只扫描`info locals`能列出的变量，这个对象就可能在传给`f`之前被回收。

NLang把这类中间结果暂存在栈帧里。编译器用两个比特标记每个非参数槽位。一个比特表示这里可能存放字符串句柄，另一个表示可能存放堆对象索引。两位都为零，GC就跳过这个槽位。两位都为一，则按两种可能分别检查。

调试器根据声明位置筛选可见的变量。GC根据槽位类型查找可能的引用，连尚未传给`f`的临时结果也要检查。

### 暂停期间的共享数据

调试暂停期间，NLang会阻止调度器分派新的执行上下文。已经在其他工作线程上运行的代码仍可能继续执行。假设A在命中断点前已经把`it`指向的对象放进共享队列，B就可能取出它并修改`name`。这时连续两次执行`p it`，A的槽位里保存的引用没有变，显示出来的名字却可能不同。

回到开头的缓存问题。如果两次检查之间数据变了，先确认变量窗口有没有调用程序里的方法，再看还有哪些线程能写入同一个对象。这两件事都可能发生在你按下“继续”之前。

## 参考

- [GDB手册 · Calling Program Functions](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Calling.html)
- [DWARF 5标准 · 第2.6节，Location Descriptions](https://dwarfstd.org/doc/DWARF5.pdf)
- [JDWP规范 · ObjectReference.InvokeMethod](https://docs.oracle.com/en/java/javase/21/docs/specs/jdwp/jdwp-protocol.html#JDWP_ObjectReference_InvokeMethod)
- [调试器实现（一）：断点停在哪里](https://blog.csdn.net/DLite/article/details/172114827)
- [调试器实现（二）：断点的解析与绑定](https://blog.csdn.net/DLite/article/details/172712334)

文中示例与描述对应NLang 0.13.22。

仓库地址：[github.com/dliting/nlang](https://github.com/dliting/nlang)

版本下载：[github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
