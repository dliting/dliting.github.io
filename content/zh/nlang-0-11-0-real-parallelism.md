---
slug: nlang-0-11-0-real-parallelism
title: "NLang 0.11.0 发布：从假并行到真并行"
date: 2026-11-04
series: 编译技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170044879
  date: 2026-11-04
---
2026 年 10 月 28 日，0.11.0 发布。0.10.0 那篇的结尾留了一句：并发已经能用，但还用不上多核。这次补的就是那个缺口。

从 0.10.3 到 0.11.0 一共二十一个版本，主线只有一条：把 0.10.0 时期"虚假的并行"换成真的。全局解释器锁被拆成五把域锁，`Semaphore`、`ReentrantMutex`、`AtomicInt` 三个原语到位，`Promise` 和 `Future.selectAny` 补全了 Future，调试器能同时观察所有并发上下文。语言面另有初始化语法与跨模块访问两项补充，以及一批把静默错误提前到编译期的收紧。

**阅读提示** ：文中术语在首次出现处附有简短说明；只想先看变更清单的话，读完速览表和破坏性变更清单即可。

## 一眼看懂

| 方向 | 这一版带来了什么 |
| --- | --- |
| 并行 | 纯计算的循环可以同时在多个载体上跑（0.10.15）；一把存储锁拆成五把域锁，通道来回传消息的压测吞吐提升 22%~79%（0.10.16） |
| 并发原语 | `Semaphore` 成为内建句柄类（0.10.17）；`ReentrantMutex`（0.10.21）与 `AtomicInt`（0.10.22）进入 `concurrent` 包；`WaitGroup` 自 0.10.3 起可用 |
| Future | `spawn` 带回返回值（0.10.3）；`Promise` 手工完成源与 `Future.selectAny` 多路等待（0.11.0） |
| 调试 | 任一上下文命中断点即全体暂停；`ndb` 增加 `threads` 与 `t <id>`（0.10.4）；nide 调试页改为上下文树（0.10.5） |
| 语言 | 结构体构造器与字段初始化器、逗号声明完整形态、字面量推断、跨模块字段访问（0.10.6~0.10.14） |
| 内建类 | `Mutex`、`Semaphore`、`Thread`、异常家族、`Object` 改为预置包源码声明（0.10.19） |
| 收紧 | `thread` 显式导入、私有字段、初始化器条目形态、模块映像格式 2.8/2.9 |

## 升级前必读：破坏性变更

下面每一条都说明两件事：原来能跑的代码会怎样，需要改什么。按自己的情况对号：只写普通业务代码、没碰过 `thread.spawn` 的，直接升级就行，这六条粗读一遍够用；代码里已经有并发的，前三条要动手改；自己用 C++ 写 native 模块的，只有最后一条与你有关。

**`thread` 要显式导入（0.10.3）。** 0.10.1 及之前，`thread` 是保留包名，`thread.spawn` 直接可用；0.10.3 起它成了普通标准库包，用到 `spawn`、`join`、`yield`、`id`、`sleep` 的文件都要补一行 `import thread;`。

**模块映像格式升了两版（0.10.6 的 2.8、0.10.14 的 2.9）。** 旧的 `.ncu`（编译产物的扩展名）必须用新工具链重编，直接运行旧产物会被拒绝。导出模块重编后导入方没跟着重编时，链接器会明确报错要求重编，不再静默绑错。

**私有字段不能从类外读了（0.10.6）。** 经实例读取默认私有的类字段现在编译期拒绝；类外要访问的字段，声明为 `public`。

**初始化器里条目形态错误变成编译错误（0.10.9）。** 过去这些写法静默丢数据：`List<int> l = {x: 1};` 键被丢弃、只收到值，`Dict<string, int> d = {1, 2};` 什么也没存，`S s = {"a": 1};` 按字段声明顺序位置填充，`{a: 1}` 里的 `a` 被当成字符串 `"a"`。现在全部拒绝。其中 Dict 的标识符键在 0.10.10 以表达式键的形式恢复：`{a: 1}` 现在按变量 `a` 求值。

**内建类改预置包带来的解析变化（0.10.19）。** 用户根级类与内建同名时，现在每个位点都解析到用户类——此前裸构造 `Semaphore()` 还会绑定到内建版本。`using Semaphore = int;` 这类别名不能再覆盖预置名。`catch` 变量只在自己的子句内可见，其后再在外层声明同名变量是正常局部声明。

**早于 0.10.1 的 native 模块要重建（ABI v5）。** 这一条只影响自己用 C++ 写扩展的人。声明为阻塞的原生调用按 ABI v5 注册，旧模块要用新 ABI 重新编译；装载器拒绝旧版本，不提供兼容层。

## 从虚假并行到真实并行

### 0.10.0 的起点

0.10.0 已经有真实的并发，却没有真实的并行。全局解释器锁（GIL，Global Interpreter Lock）让任何时刻只有一个载体真正在执行字节码。

当初装这把锁是为了省事：VM 的堆、容器、字符串池都不是线程安全的，用一把锁把它们整体罩住，写起来最不容易出错。代价是所有并发都排在这一把锁上——无论程序里开了多少任务，真正跑字节码的永远只有一个。

NLang 的并发不是一任务一线程。上下文（context，也叫虚拟线程）是一个任务，`thread.spawn` 每调用一次多一个，几千个也不稀奇。载体（carrier）就是操作系统线程，活是它干的。调度器把上千个上下文摊到四个载体上，每个上下文轮到自己的时候，借一个载体跑一小段，然后交还。上下文主动交出载体、等条件满足再回来，这个动作叫停泊（park）。要是不这么摊，一个上下文配一个操作系统线程，一千个上下文就要一千个线程，每个线程的栈和切换开销都实打实，程序还没开始干活就先被调度压垮了。

于是 0.10.0 的状态是：并发是真实的，上千个上下文都在推进；并行是虚假的，任何时刻只有一个在跑字节码。这一版要做的，就是把"虚假"这部分一点点换成真的。

### 0.10.15：先放开纯计算

不碰共享状态的代码最先被放开。上下文里那些不碰堆、不碰字符串、不碰容器的循环和计算，不再持锁执行；要读写对象的代码仍然串行。

```
import thread;
import io;

void crunch() {
    int total = 0;
    for (int i = 0; i < 1000000; i = i + 1) {
        total = total + i;
    }
    io.print("done ${total}");
}

int main() {
    Thread a = thread.spawn(crunch);
    Thread b = thread.spawn(crunch);
    thread.join(a);
    thread.join(b);
    return 0;
}
```

两个 `crunch` 里没有任何共享状态，它们的循环可以重叠着跑。这一步没有改变任何可观察语义——单载体程序的输出逐字节不变，它只是让纯计算的上下文随载体数扩展，不再一次只跑一个。

### 0.10.16：一把锁变五把

剩下的存储锁按域拆开。原本独占的一把锁分成五把：容器管数组和字典的增删改，同步原语管锁和信号量自己的等待队列，流管文件和终端读写，字符串维护管字符串池，分配器管向操作系统要内存。这几类数据彼此不相干，各持一把锁，不同域的操作互不阻塞。对象字段读写不持锁，内存分配走每载体私有的空闲链表。

域锁是按存储域拆分锁的通用并发设计模式，不是 NLang 独创。NLang 的 VM 目前主要通过域锁来实现内部存储的并发保护，把它实例化为这五把；此外还有少量辅助并发逻辑，比如每载体的私有空闲表、上下文停泊交接时短暂不持锁的那一小段。

拆分不改变域内的顺序：同一域内的操作仍然串行，省掉的是跨域等待，域内该排的队照排。两个上下文通过通道来回传消息（常说的乒乓）的压测里，吞吐比拆分前提升 22% 到 79%。

### 共享语义被定义

拆分之后，"多个载体同时碰一个对象"的语义得定下来。0.10.16 的定义是：对象经 `spawn` 实参或 channel 跨载体共享之后，字段的并发读写构成数据竞争，后果是可能读到中间状态的值，但不会破坏内存结构。需要互斥时用 `Mutex` 自行协调；容器、字符串、流由 VM 串行化保护，可以放心共享。

```
import concurrent;
import thread;
import io;

class Counter {
    public Mutex gate;
    public int value;
    public void bump() {
        for (int i = 0; i < 10; i = i + 1) {
            gate.lock();
            value = value + 1;
            gate.unlock();
        }
    }
}

int main() {
    Counter c = Counter();
    c.gate = Mutex();
    Thread a = thread.spawn(c.bump);
    Thread b = thread.spawn(c.bump);
    thread.join(a);
    thread.join(b);
    int total = c.value;
    io.print("value ${total}");   // 一定是 20
    return 0;
}
```

去掉 `lock`/`unlock`，这段代码不会崩溃，也不会把内存写坏，但终值可能少于 20——某个上下文读到的 `value` 是别人改了一半的旧值。同样的竞争在 C++ 里属于未定义行为，编译器可以假设它从不发生；这里被限定为"读到过渡值"，最坏情况由语言兜住。

### native 调用与锁的交接

native 指用宿主语言（C++）实现、供 NLang 调用的函数；宿主指嵌入 NLang 运行时的程序。

声明为阻塞的 native，调用方上下文停泊等待，等的时候所持的域锁一并放开——抱着锁去等，别的载体就永远等不到这把锁，这是死锁最经典的形态。非阻塞的 native 不允许等待，宿主注册的回调一律按阻塞协议处理。native 模块作者由此知道自己在锁体系中的约束，绕开协议就等于绕开整个并发保护。

### 确定性

多载体下，上下文的交错次序不确定。单载体是默认配置，同时提供确定性：同样的程序每次产生同样的交错。

程序正确性只依赖同步操作提供的 happens-before 保证（先行发生：一个操作的结果对另一个操作可见）。`join`、channel 收发、加锁解锁、信号量都提供这层保证。`spawn` 与 `join` 这一对最容易搞混：上下文 A `spawn` 出 B 再 `join` 等待，B 写入的数据，A 在 `join` 返回之后一定读到新值。

```
import thread;
import io;

class Writer {
    public int data;
    public void run() {
        data = 42;
    }
}

int main() {
    Writer w = Writer();
    Thread t = thread.spawn(w.run);
    thread.join(t);
    int seen = w.data;
    io.print("after join: ${seen}");   // 一定是 42
    return 0;
}
```

### 实现侧：测量、出队与回收

**测量基线。** 0.10.5 给锁装了两个内部计数器（CHANGELOG 里叫白盒计数器，意思是 VM 自己能读到里面的等待数据）：累计 GIL 等待时长、争用次数（开始获取时已有其他等待者排队）。改动前后的吞吐变化因此有基线可对照，不靠感觉。

**出队策略。** 排队公平落在出队顺序上：一个排了很久的上下文，不能永远轮不到。0.10.4 规定载体出队时扫描队首的定长窗口，优先取其中自己此前运行过、且排队最早的一个上下文；从未被调度过的上下文与任何载体匹配；窗口内没有匹配才取队首。每次出队恰好消费一条，不会有上下文一直排不上队；单载体下窗口内全部匹配，队列仍是严格先进先出。

**垃圾回收。** 回收前所有载体推进到下一个安全点，即可以安全暂停、对象状态完整的位置——函数入口、循环回边、`spawn` 三类。最后到达的那个载体执行标记清扫；各载体都已停稳，回收过程不需要获取任何域锁（0.10.12 引入，0.10.15 扩到多载体，0.10.16 起免域锁）。

停泊在 channel 接收或 `join` 上的上下文同样不受影响。GC 判断对象死活的方式是从"根"出发，顺着引用一路找下去，找得到的都算活着，根就是那些一定还在用的起点，比如栈上的局部变量、全局变量。停泊中的上下文等的那个结果还在 VM 手里，没交给任何变量，按这套规则就会被当成垃圾——所以扫描时把尚未取回的结果单元直接算作根，宁可多留一会，也不误回收（0.10.16）。

回收阈值也装了回退（0.10.12）：抬升到存储区历史峰值规模与两倍存活数中的较大者，短命对象高频分配的负载不再每个安全点都触发回收。

## 并发原语补全

### Channel 的容量与关闭（0.10.3）

`Channel(n)` 给缓冲定容，缓冲满时 `send` 会停泊，等待的发送方按先进先出顺序被唤醒。`close()` 先排空缓冲，再以 `ChannelClosedException` 唤醒其余等待者。以前通道一关，`recv` 就返回 `null`，接收方分不清"暂时没数据"和"以后不会再有"；现在关闭是一个可捕获的广播信号，接收方用 `try`/`catch` 结束循环的"关闭即广播"模式直接可用。

```
import concurrent;
import thread;
import io;

class Receiver {
    public string name;
    public Channel<int> feed;
    public int got;
    public void run() {
        while (true) {
            try {
                int v = feed.recv();
                got = got + v;
            } catch (ChannelClosedException e) {
                io.print("${name}: closed");
                break;
            }
        }
    }
}

int main() {
    Channel<int> c = {};
    Receiver r1 = Receiver();
    r1.name = "R1";
    r1.feed = c;
    Thread t1 = thread.spawn(r1.run);
    for (int i = 1; i <= 5; i = i + 1) {
        c.send(i);
    }
    c.close();          // 一个 close，所有接收者同时收尾
    thread.join(t1);
    return 0;
}
```

`Channel<int> c = {};` 是容量缺省的写法，等价于无界。

### WaitGroup：等一批任务（0.10.3）

`add` 登记数量，任务结束时调用 `done()`，`wait` 停泊到计数归零，与 Go 的同名工具同形。它不需要 `Thread` 句柄，适合派发一批、等全部结束的场景。

```
import concurrent;
import thread;
import io;

class Job {
    public WaitGroup wg;
    public void work() {
        io.print("working");
        wg.done();
    }
}

int main() {
    WaitGroup wg = WaitGroup();
    wg.add(2);
    Job a = Job();
    a.wg = wg;
    Job b = Job();
    b.wg = wg;
    Thread ta = thread.spawn(a.work);
    Thread tb = thread.spawn(b.work);
    wg.wait();
    thread.join(ta);
    thread.join(tb);
    io.print("batch done");
    return 0;
}
```

### Semaphore：限制并发度（0.10.17）

`Semaphore(n)` 限制同时进入某段代码的任务数。许可用完之后再调 `acquire()` 会停泊，等待者按先进先出顺序被唤醒。`release()` 把许可直接移交给队首等待者，不要求调用者持有许可，计数也可以超过初值，与 Java、Python 同语义；`tryAcquire()` 是非停泊探测，不会卡住，在回调、字符串格式化这类会被 VM 重新进入的代码里调也安全。

```
import concurrent;
import thread;
import io;

class Downloader {
    public Semaphore slots;
    public void fetch() {
        slots.acquire();
        io.print("start download");
        thread.sleep(10);
        slots.release();
    }
}

int main() {
    Downloader d = Downloader();
    d.slots = Semaphore(3);        // 最多三个任务同时进入
    Thread a = thread.spawn(d.fetch);
    Thread b = thread.spawn(d.fetch);
    Thread c = thread.spawn(d.fetch);
    Thread e = thread.spawn(d.fetch);
    thread.join(a);
    thread.join(b);
    thread.join(c);
    thread.join(e);
    return 0;
}
```

四个任务抢三个许可，总有一个在 `acquire()` 上排队。默认单载体，任务本来就一个一个跑，所以这段输出看不出限流；把载体数调上去，才会看到第四个卡在 `acquire()` 那里。限流、信号开关、轮询三种用法在手册的 Semaphore 页里各有示例。

### 登记与停泊必须分开（0.10.18）

`acquire()` 的等待分两步：先在等待队列登记，再真正停泊。两步分开是为了避免"已登记却错过唤醒"的丢失唤醒。

这条路径的衔接，0.10.18 收紧过一次。对已登记、尚未停泊的等待者，释放方在其登记记录上交付一个标记（stamp），由等待者在重新检查时同步消费；只有完成停泊的等待者，才通过唤醒交付。若在标记路径上额外发送唤醒，这个唤醒是多余的——登记方的重新检查会同步消费标记，不依赖它。而且调度器锁不保证公平，迟到的唤醒会落在该等待者随后在别的同步原语上的一次无关停泊里，把尚未获得许可的上下文错误地置为可运行。

0.10.18 修的是同一个模式的两个入口：unlock 与 release 此前都越过界，标记路径与唤醒路径的职责本应互斥。三载体起测试时表现为同时进入临界区的任务多于许可数（`Semaphore(2)` 放进去三个）、偶发 `Mutex.unlock without holding the lock` 和许可丢失型死锁，根源都是同一个。日常写 `acquire()`/`release()` 碰不到这些，它们只在多载体下才成立。

多余的唤醒不是双保险，是缺陷来源。

### ReentrantMutex：允许重入（0.10.21）

同一个上下文重复加锁时，每加一次持有计数增一，解锁减一，减到零才释放。组合方法和递归调用自身的方法因此不再自死锁。

```
import concurrent;
import thread;
import io;

class Service {
    public ReentrantMutex gate;
    public int count;

    public void outer() {
        gate.lock();
        this.inner();       // inner 再加同一把锁：计数增一，不挂起
        count = count + 1;
        gate.unlock();
    }

    public void inner() {
        gate.lock();
        count = count + 10;
        gate.unlock();
    }
}

int main() {
    Service s = Service();
    s.gate = ReentrantMutex();
    Thread t = thread.spawn(s.outer);
    thread.join(t);
    int amount = s.count;
    io.print("count ${amount}");   // 11
    return 0;
}
```

同样的情形在普通 `Mutex` 上直接死锁，其自重入死锁报告保留，作为组合方法设计错误的信号。两把锁都留着，理由不一样：`Mutex` 让问题在第一次就暴露，`ReentrantMutex` 给确需组合的地方一条退路。

### AtomicInt：不借道互斥的计数器（0.10.22）

计数器、标志位、序号不用再借道粗粒度互斥：`load`、`store`、`compareExchange`（CAS），外加一族 Java `getAndX` 命名风格的取旧写新方法。所有方法都不停泊。

CAS 是比较并交换：当前值等于预期旧值才写入新值并返回 true，否则什么也不改、返回 false。`compareExchange(0, 1)` 因此是"读-判-写"唯一的原子复合，天然表达"只许一次"的初始化。

```
import concurrent;
import thread;
import io;

class Bumper {
    public AtomicInt counter;
    public void bump() {
        int i = 0;
        while (i < 2500) {
            counter.addAndGet(1);   // 读-改-写一步完成，不会丢更新
            i = i + 1;
        }
    }
}

int main() {
    Bumper b = Bumper();
    b.counter = AtomicInt(0);
    Thread a = thread.spawn(b.bump);
    Thread c = thread.spawn(b.bump);
    thread.join(a);
    thread.join(c);
    int total = b.counter.load();
    io.print("counter ${total}");   // 恒为 5000
    return 0;
}
```

## Future、Promise 与 selectAny

Future 在 0.10.3 就有了，Promise 和 selectAny 是这一版新加的。

### spawn 带回返回值

把一个有返回值、不带参数的函数交给 `thread.spawn`，拿回来的是 `Future<T>`，不是 `Thread`。Future 是一张"值还没算完、但一定会到"的凭据，`get()` 取的时候如果还没好，就在那里等。

```
import thread;
import io;

int heavyCompute() {
    io.print("task: computing 6*7");
    return 6 * 7;
}

int main() {
    Future<int> f = thread.spawn(heavyCompute);
    io.print("main: free to run until the value is needed");
    int answer = f.get();
    io.print("main: future delivered ${answer}");
    return 0;
}
```

`get()` 阻塞取值，任务失败时把原始异常对象重新抛给调用方，`message` 和 `backtrace` 一并保留。`isDone()` 是非停泊查询。多个上下文可以对同一个 Future 取值，各自被唤醒。

这里没有 `await` 关键字。调用方不需要把函数声明成异步，调用链上的函数也不必随之修改签名；async/await 语言里那个标记会沿调用链一路传染，这里没有这个问题。`f.get()` 直接写在表达式中间，读起来仍是顺序代码。

### Promise：值不来自 spawn

值来自外部事件回调、或多个生产者汇聚时，用 `Promise` 手工完成一个 Future。`Promise()` 创建完成源，`future()` 取出对应的 `Future<T>` 视图；`complete(value)` 在调度器锁内原子完成，第一个调用生效，其余返回 false；`completeExceptionally(e)` 以异常完成；任意上下文都可以调用。

```
import thread;
import io;

class Waiter {
    public Promise<int> p;
    public void fire() { p.complete(42); }
}

int main() {
    Promise<int> p = Promise();
    Future<int> f = p.future();
    Waiter w = Waiter();
    w.p = p;
    Thread t = thread.spawn(w.fire);
    int value = f.get();
    io.print("got ${value}");
    thread.join(t);
    return 0;
}
```

实现上复用了 Future 的既有机制：Promise 背后是一个从不被调度的上下文，完成即写入结果并唤醒等待者，没有为它新增调度机制。

### selectAny：等第一个完成的

`Future.selectAny(futures)` 传入 Future 数组，停泊等待任意一个完成，谁先到就返回谁的下标。多个成员已经完成时取最小下标；失败也算"到了"，异常留到 `get()` 时才抛；数组里可以出现重复成员，没被选中的任务继续跑。

```
import thread;
import io;

int sourceSlow() { thread.sleep(60); return 30; }
int sourceFast() { return 20; }

int main() {
    Future<int> a = thread.spawn(sourceSlow);
    Future<int> b = thread.spawn(sourceFast);
    Future<int>[] arr = [a, b];
    int winner = Future.selectAny(arr);
    int total = a.get() + b.get();
    io.print("winner ${winner}, total ${total}");   // winner 1, total 50
    return 0;
}
```

空数组、`null` 成员等非法实参在运行时报错；上下文等待自己的 Future 是不可捕获的致命错误。有了 selectAny，此前"每个源派生一个等待者、经通道汇聚"的写法仍然可用，但同一形态现在压成一行静态调用。

### 未观测的失败不再无声

`spawn` 出去的任务以未捕获异常结束、又从未被 `join` 或 `get()` 观察时，过去没有任何报告，程序正常退出。现在运行结束时输出到 stderr，每个未观察的任务一行：

```
NLang VM: spawned task ... failed with uncaught ... (never joined)
```

与 Python 的 Task exception was never retrieved 同思路。已被 `join` 或 `get()` 观察过的失败保持静默，退出码不变。

## 多上下文调试

断点在任一上下文命中即全体暂停：调试器冻结所有载体，暂停期间到期的定时器顺延到恢复之后处理。0.10.4 给 `ndb` 加了 `threads` 与 `t <id>`：前者列出全部上下文及其状态和位置，后者切换焦点。随后的 `bt`（看调用栈）、`frame`、`info locals`（看局部变量）都作用于这个焦点，停泊中的帧同样可查。

```
$ ndb prog.ncu
Stopped: prog.main (prog.n:14)
(ndb) threads
  0  parked-chan-recv  prog.main (prog.n:14)
* 1  runnable@0  run (prog.n:6)
(ndb) t 0
* 0  parked-chan-recv  prog.main (prog.n:14)
(ndb) bt
#0  prog.main (prog.n:14)
```

`threads` 每行给出焦点标记、编号、调度状态与最内层帧位置；`runnable@0` 表示它正被 0 号载体执行，`parked-chan-recv` 表示它停泊在通道接收上。带 `@载体` 后缀的上下文，帧在载体调用栈上，停机时查不到；等它挂起或终结后才有内容。
![在这里插入图片描述](/assets/img/nlang-0-11-0-real-parallelism/88ef844aa22048febd159c75ac68c6c7.png)

nide 的调试页在 0.10.5 改为上下文树：每行一个上下文，状态带载体编号后缀，例如 `Parked(c2)`，行内同时显示当前位置；点击一行同时切换观察对象与单步目标。选中一个停泊的上下文执行单步，其余上下文继续运行，它被唤醒后停在下一语句。每次暂停自动把焦点切回触发这次暂停的上下文。

## 语言面：初始化语法与跨模块访问

下面这些是同期并进来的语言特性，和并发特性在同一批版本里发布。

### 结构体与声明

结构体有了构造器、字段初始化和构造重载，初始化时也能用具名实参。同批还有接口的静态方法与静态常量，以及 `<<=`、`>>=`。

```
import io;

struct Point {
    int x;
    int y;
    public Point(int a, int b) {
        x = a;
        y = b;
    }
}

int main() {
    Point p = Point(2, 3);          // 构造器：x 取 2，y 取 3
    Point q = Point{x: 4, y: 5};    // 按名字装配
    int px = p.x;
    int qy = q.y;
    io.print("${px} ${qy}");       // 2 5
    return 0;
}
```

逗号之后，每个声明项都可以使用首项的完整形态（0.10.7）。`int a[3], b[2] = [4, 5];` 合法，每对方括号只属于自己；`int a[3], b;` 里的 `b` 是普通 int，不会从前面继承数组类型。

### 字面量

数组字面量不用写类型也能推断元素类型，`[1, 2].length()` 直接可用；`foreach (int x in {1, 2, 3})` 也合法。Dict 的键可以是任意表达式，不再限于字符串字面量；键先于值求值、条目自左向右，重复键按 `set()` 语义覆盖（0.10.10）。

### 跨模块访问

导入 struct 的 public 字段现在可读写，按字段名装配的写法也跟着成立：

```
lib.Vec v = {x: 1, y: 2};
```

枚举连类型、成员值、成员方法与 `toString` 一起可达。同名同参数个数的跨模块重载，调用点按参数类型完成选择，链接期把调用绑定到被选重载在导出单元中的记录，不再报歧义；导出模块重编后导入方产物过期时，链接器明确报错要求重编。

### 一批收紧

这批改动有共同点：数据在静默中丢失或变形。List 初始化的带键条目丢键，Dict 的无键条目直接消失，`{a: 1}` 里的 `a` 被当成字符串 `"a"`，struct 初始化里的字符串键按位置填字段——现在全部是编译错误（0.10.9）。private 字段的外部读取同样在编译期拒绝（0.10.6）。其中 Dict 的标识符键在 0.10.10 以表达式键的形式重新允许，按变量求值，不再静默当字符串。

脚本语言的宽松，不应以静默丢失数据为代价。

## 内建类改为源码声明

`Mutex`、`Semaphore`、`Thread`、异常家族和 `Object` 此前以编译器内部合成类的形式存在，签名藏在实现里。0.10.19 把它们改写为一个随工具链发布的预置包，每个构建自动导入：构造器参数表、方法集合就是源码里声明的样子，悬停、跳转、补全按普通声明对待。空类体 `class Thread { }` 同时合法。

同名的优先级随之统一。用户根级类命名为 `Semaphore` 时，类型引用、构造调用、成员查找每一处都解析到用户类，此前构造处还会绑定到内建版本。`using` 别名不再能覆盖预置名。`catch` 变量作用域限定在自己的子句内；用户 `throw` 的异常 `backtrace` 可读，返回空列表，不再第一次读取就抛运行错误。

## 其他变化

- `thread` 包改为显式 `import thread;`（0.10.3，破坏性变更）；模块映像格式两次升版（v2.8、v2.9），旧产物需用新工具链重编。
- `examples/` 新增八个并发示例——spawn 与 join、Future、通道流水线、Mutex、Semaphore、WaitGroup、close 广播退出、载体数演示，全部纳入示例测试门禁；并发章按"什么任务用什么工具"重写（0.10.11）。
- 用户手册 190 页逐条对照真实行为审核：每个代码示例真实编译运行，错误示例的期望诊断按原文逐字核对（0.10.13）。
- 运行终止清理的两处修复（0.10.12）：还停在阻塞 native 里的载体会污染下一轮运行的垃圾回收根集合与调度状态，现按运行代号（每次运行递增的编号）检查，代号不符即静默退出；并发阻塞 native 的垃圾回收根登记改按属主移除，不再互相截断。

## 参考

本文涉及的机制在《并发语言实现》系列六篇中展开：

- [《并发语言实现（一）：并发模型的选择》](https://blog.csdn.net/DLite/article/details/169451720)
- [《并发语言实现（二）：锁与原子操作》](https://blog.csdn.net/DLite/article/details/169552814)
- [《并发语言实现（三）：通道》](https://blog.csdn.net/DLite/article/details/169618102)
- [《并发语言实现（四）：Future/Promise与多路等待》](https://blog.csdn.net/DLite/article/details/169735225)
- [《并发语言实现（五）：定时器与调度器》](https://blog.csdn.net/DLite/article/details/169837599)
- [《并发语言实现（六）：GC与多核》](https://blog.csdn.net/DLite/article/details/169937936)

## 下载

- 仓库：[github.com/dliting/nlang](https://github.com/dliting/nlang)
- 下载：[github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

以上描述对应 NLang 0.11.0，后续版本可能调整；0.10.3 及以后的各版本见 releases 页面。

## 最后

回到 0.10.0 的那个判断：并发是真实的，并行是虚假的。0.11.0 把"虚假"往前推了一段——纯计算随载体数扩展，对象密集的操作仍在等更细的锁。同期还有另一条线：语言不再静默猜测意图，过去静默丢失数据的地方，现在编译期就拒绝。

如果你写过那种到处加锁、跑一百次偶发卡死一次、又查不出在哪的并发代码，这一版想做的就是收掉那种不确定性：要么在编译期被拦住，要么在运行时有确定的行为可查。
