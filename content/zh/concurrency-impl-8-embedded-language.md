---
slug: concurrency-impl-8-embedded-language
title: "并发语言实现（八）：并发与嵌入语言"
date: 2026-11-06
series: 编译技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170183969
  date: 2026-11-06
---
插件和界面用脚本写的桌面软件，最难查的一类故障是脚本阻塞宿主。这类故障的现象往往很一致：启动时窗口被卡住，进程还在，CPU不高，日志里什么都没有。开发机上复现不了，用户那边却每次都能复现。

进一步挖掘，发现卡住的不是C++自己的主循环，而是一个脚本函数。再接上调试器看，才知道有个插件在启动时调一个叫`host.confirm`的函数时停住了。停顿只是表象。往下追会看到，脚本停住的时候，C++那条线程也被它占着。更麻烦的是调用会套起来，插件调`saveFile`，`saveFile`回调插件里的`onProgress`，`onProgress`再调`host.log`。调用栈上压了好几层，出了问题很难说清卡在哪一层。情况似乎越来越复杂，时间也越来越紧迫，最好只好问用户要不要恢复上次的工程。

这类故障耗人的地方不是停机，而是事后没人说得清该由哪一边修复。

跨语言调用，有两个方面。[《并发与本地调用》](https://blog.csdn.net/DLite/article/details/170124784)写的是NLang调用C++原生代码，这一篇写的是C++原生代码调用NLang。后者也被称为脚本嵌入。与单独启动一个进程运行脚本不同，被嵌入的脚本和宿主程序（如C++）是在同一个进程空间运行的。

宿主这个词，两篇里指的不是同一方。本篇说宿主，指C++这一方；在上一篇本地调用的语境中，指NLang的解释器这一方。

调用的方向反过来之后，需要关注的问题也换了一批：线程归谁、回调算不算阻塞、输出写到哪儿、反向调用能不能停下来等。这几个问题，Lua、V8、CPython、JNI都碰到过，答案各不相同。

## 一、把脚本装进进程，省掉的和换来的

把脚本装进进程，省掉的是跨进程的交接成本，换来的是共用地址空间的风险。子进程那套隔离彻底，脚本崩了不连累宿主，两边的语言、版本、崩溃处理各自独立；代价是数据要先序列化才能过边界，一次调用一来一回有延迟，出了问题得跨两道边界查。

嵌入省掉这些，代价是脚本里一次野指针、一次死循环，都能直接伤到宿主。这两笔账背后是同一句话：谁拥有进程，谁就得替跨边界的所有约定负责。

最小的一次嵌入长这样：

```
#include "nlang/embed/NLang.h"

int main() {
    nlang::initialize();
    nlang::Interpreter itp;
    itp.load("app.ncu");
    return itp.run();
}
```

一个`Interpreter`只对应一段程序：`load`、`runSource`、`runFile`三选一，`run`至多一次，返回脚本`main`的退出码，`call`可以调任意多次。这里有个选择要提前定：想跑第二段脚本，是再建一个实例，还是复用这个？我的做法是再建一个，两个实例之间不共享状态，也就不用去猜两段程序会怎么互相影响。

`load`装的是编译出来的`.ncu`。想直接跑源码就换`runSource`，它内部编译再执行，顶层`return`的值就是退出码。

## 二、一个解释器实例，一条线程

多数语言，解释器实例背后只有一条线程在跑。

Lua手册里写明了：`thread`类型指的是协程，与操作系统线程无关；库本身可重入，不持有全局变量，但也没给多线程同步机制。两条线程共用一个state，只能靠调用方自己保证串行。常见做法是每条线程各开一个。

V8的`Isolate`一样。文档写的是“任意时刻至多被一条线程进入”，别的线程要进来，先用`v8::Locker`同步。

JNI更彻底，`JNIEnv`只在当前线程有效。原生线程要调Java，先`AttachCurrentThread`挂上去，用完`DetachCurrentThread`。

它们的理由是同一条：解释器实例的状态是动态变化的，求值栈、指令指针、回收记录、当前异常，全都随执行变。这套状态只能由一条线程来动。如果让两条线程共用一个实例，等于共用一整套可变状态，锁要付多少成本，看两边争用有多频繁，争用一多，并行省下的时间就还回去了。

对于NLang来说，在简单的情况下，可以通过`Interpreter`来实现脚本嵌入运行。一个`Interpreter`实例背后只有一个线程在跑。脚本里那些并发跑的任务，`thread.spawn`起的、通道上等的，都在这条线程上排队，一个挂起了，下一个接着上，同一时刻只有一个在解释字节码。

单一线程下，脚本内部的并发照常工作，`thread.spawn`起的任务、通道和`Future/Promise`都在这一条线程上轮转，不涉及跨线程共享（这套调度详见[《并发语言实现（一）：并发模型的选择》](https://blog.csdn.net/DLite/article/details/169451720)）。宿主注册进去的函数也因此串行，同一时刻只有一个在跑，不用担心脚本在你执行到一半的时候改某个对象。

但是NLang没有止步于此，它也支持脚本嵌入的多线程并发，相对于只支持单一嵌入线程的脚本语言更强大。宿主方想要脚本支持多线程，需要下沉到NLang的`VmExecutor`这一层，在`Execute`之前调`SetCarrierThreadCount(n)`。NLang的`Interpreter`可以看作是`VmExecutor`的一个简易封装，只支持单载体嵌入。

## 三、把C++的函数交给脚本：没有库，也没有ABI

脚本能用的东西，只有脚本运行时交到它手里的那些。想要一个只有C++宿主知道的值，需要由C++通过注册函数送进去。

这就需要两边各做一半。C++调`registerHostFunction`，给一个名字、一段代码，脚本运行时把它记在表里；脚本侧声明一个同名函数，两边对上，调用就落到那段代码上。

本地调用（Native Call）那套在这里一样都用不上。那边发起方是NLang，C++代码躺在另一个动态库里，按ABI导符号，加载器还得先验版本；这里发起方是C++，NLang装在它的进程里，登记的是一段普通C++代码，没有库要加载，没有ABI要核，版本探针也用不上。例如，假设脚本想知道“上次保存后过了多久”这件事，脚本里写成：

```
import io;
native long msSinceSave();
int main() {
    long elapsed = msSinceSave();
    io.print("上次保存到现在 ${elapsed} 毫秒");
    return 0;
}
```

C++这边，注册写成这样：

```
#include <chrono>
#include <cstdint>
#include "nlang/embed/NLang.h"

nlang::Interpreter itp;
static const auto savedAt = std::chrono::steady_clock::now();

itp.registerHostFunction("host", "msSinceSave",
    [](const std::vector<nlang::Value>&) {
        auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now() - savedAt).count();
        return nlang::Value(int32_t(ms));
    });
```

注册进去的函数，只在脚本执行到那一行时被调用，那时候脚本就停在那里。脚本运行时对它一律按阻塞处理，这套协议详见上一篇([https://blog.csdn.net/DLite/article/details/170124784](https://blog.csdn.net/DLite/article/details/170124784))。

按阻塞处理是要付代价的：这段C++跑多久，这次脚本调用就得等多久，同一实例上别的任务这段时间都停下来。换来一条确定的规矩：宿主写的代码，脚本运行时看不见它要跑多久，与其猜，不如一律当成会合等待。

把回调一律当会合等待，这条规矩在别的语言里也有对应的做法。Lua的C函数在`lua_pcall`里跑多久，调用方就等多久，这期间其他线程进不了这条状态；Python的`PyObject_Call`握着GIL，别的线程进不来。

在NLang中，异常穿过这条调用边界时，两个方向都通。回调抛出的C++异常，到脚本侧变成可`catch`的`Exception`；脚本抛出的异常穿过回调时保持原实例，宿主拿到的是同一个对象。写插件系统时这条很有用，插件抛出的异常，宿主能原样转给用户，不用重新构造一个。

## 四、脚本的输出与输入

输出和输入不影响并发正确性，漏了却会在接入日志和命令行时立刻卡住。它们决定的是另一件事：脚本能看到什么，由谁决定。

脚本里的`print`写不到宿主的日志面板上，默认的目标是进程的标准输出。要让`print`进宿主的日志系统，注册两个回调就够了：

```
#include <cstdio>
#include "nlang/embed/NLang.h"

nlang::Interpreter itp;

itp.setOutputHandler(
    [](const char* text) { std::printf("[nlang] %s", text); },
    [](const char* text) { std::fprintf(stderr, "[nlang-err] %s", text); });
```

接管输出这件事别家也做，区别在于可以管理的范围。Python换掉`sys.stdout`就能把`print`引到别处，Lua的`print`是标准库里的C函数，注册同名的就能替换，Node的`console`是全局对象，覆盖也可以。这么换，影响的是整个进程里的所有脚本；NLang把它做成实例级的注册回调，两个`Interpreter`可以各自设置。

要让脚本读别的东西，比如从宿主的日志面板取输入，得由宿主注册一个函数，读哪儿、怎么读，都归宿主安排。输出写到哪里、输入从哪里读，这两处也由宿主定。

## 五、从C++调脚本，什么时候能停下来

宿主调用NLang的脚本有两种方式。

一种方式是`call`调脚本函数，脚本跑起来之后，宿主要调NLang的函数，走的是`call <模块名>.<函数名>`。

`call`一进脚本，控制权就交出去了，而脚本在执行途中还可能回头用VM。比如打印一个对象，触发了`toString`，就等于在脚本函数的执行途中给VM派了一个新调用。两层套在一起，形成一个环：VM等着用户方法返回，用户方法里又在用VM。[《并发语言实现（六）：GC与多核》](https://blog.csdn.net/DLite/article/details/169937936)把这个窗口叫重入求值，也讲过它为什么还能停：栈本来就搬在堆上。

要在中途停下来，环上每一层的栈帧得同时冻住，靠的还是栈在堆上这件事，挪一下指针就行，像把摊开的图纸卷起来，图纸不用重画，只换一个记号。冻结之后载体去跑别的任务，等结果回来，再在原处接着跑。早先这个窗口里的等待点一律被拒，`toString`里连`sleep`都不行；现在已经放开。

另一种方式是`run`，宿主通过调用`runSource`或`runFile`来加载源码，并自动编译运行。通过`run`调用脚本，可以支持多载体，从而支持多线程并发。

此外，`run`和`call`这两种方式也可以结合。

如果在`run`运行期之外通过`call`调脚本函数，停泊一律被拒绝。停泊就是让上下文把载体让出来，具体解释参见[《并发语言实现（一）：并发模型的选择》](https://blog.csdn.net/DLite/article/details/169451720)。这种情形下，没有载体在跑，只要一停泊，就没人接手。上下文被挂起而无人去唤醒，这个实例就废了，宿主只能重启进程。拒绝看着挺严厉，其实是唯一不给这个后果留口子的做法。

因此，NLang规定：在`run`运行期之外，凡是会让脚本停下来的调用，一律被拒绝。发生这种情况，会抛一个可捕获的运行错误，表明“这个调用窗口里没有载体在跑，停下来了没人接”。例如，被拒的情况有`thread.yield`、`thread.sleep`、没完成的`Future.get`、争用的锁、空的通道、满的缓冲等。`thread.spawn`也会被拒绝，消息会指名`spawn`：新任务没有载体可调度。

`run`运行期间触发的`call`调用不受这条规则的限制。这种情况下，载体在运行，停泊照常，其他线程的上下文接着跑。

上述两种调用窗口的差别只是有没有载体在跑。有载体时停泊，让出载体还有别人接手；而没有载体时停泊，就是无穷无尽的空等。所以要在`run`外面通过`call`调脚本函数，要么保证它不挂起，要么把并发流程放进`run`里。

宿主调脚本这件事，别的语言也在做，而且大多都是同步阻塞的。Lua先`lua_getglobal`取到函数再`lua_pcall`，调用期间那条state一直由调用方持有；Python的`PyObject_Call`、JNI的`CallStaticIntMethod`这一类、Node-API的`napi_call_function`，同样一问一答，脚本里等什么，发起调用的线程就等什么。

相比之下，NLang多抽象了一层，按“有没有载体在运行”把窗口分成两种：`run`期间脚本可以在调用中间停泊，`run`之外一律拒绝。这一层并不多余，它承认有时候宿主线程就是调度器线程，而有时候却不是。

综合上一篇讲的本地调用（脚本调宿主）的并行机制以及这一篇讨论的脚本嵌入（宿主调脚本），两种并行机制的差别如下：

|  | 脚本调宿主 | 宿主调脚本 |
| --- | --- | --- |
| 发起方 | 字节码 | C++ |
| 有没有载体在运行 | 有 | `run` 期间有，`run` 之外没有 |
| 能不能停泊 | 不能，回调执行期间占着载体 | `run` 期间能，`run` 之外拒绝 |
| 谁承担等待的成本 | 一条载体 | 宿主自己那条线程 |


## 六、多载体之后，责任落在C++这边

对于作为嵌入脚本的NLang来说，载体数调上去之后，跨边界的那部分要重新划责任。脚本内部的锁仍归VM，宿主和脚本共享的状态，得按新的规矩来。

载体一多，脚本对宿主本地函数的回调就不再串行：它可能和其他载体上的字节码同时跑，也可能和另一个回调同时跑。一个缓存、一个文件句柄、一段界面状态，只要两边都访问，就得宿主自己同步。不同步的后果不是立刻崩，是两边同时改一段状态，出错的位置离原因很远，查起来最费时间。这不是脚本VM的责任，只有宿主知道哪些资源是共享的，VM只看得见脚本里的对象。

比共享状态更容易犯的错，是把同一个解释器实例同时交给两条线程。实例不是并发原语，理由和Lua的state一样。同一个`Interpreter`一次只交给一个宿主线程驱动，两个线程同时调同一个实例是误用。重入保护是防这种误用的检查，不做并发控制。要并发，每个线程一个实例，各自跑各自的程序。

还有一项代价不写在代码里：嵌入之后的排障，要求有人同时看得懂VM的栈和宿主的调用栈。这笔成本往往落在维护这个软件的人身上，而不在写第一版的人身上。

## 结语

嵌入脚本之后，进程里同时跑着两套并发模型。一套在字节码里（如果考虑JIT更复杂），调度器说了算；一套在C++里，宿主说了算。这不是性能上的取舍，是把两套调度绑进一个进程，任何一边的假设破了，另一边都会跟着出问题。交界处的约定就那么几条：宿主函数一律按阻塞处理，本地函数的回调要短、不许抛异常，没有载体在运行的窗口不许停泊，一个解释器实例只交给一条宿主线程驱动。

脚本VM保证脚本自己的并发语义，C++宿主保证跨边界的共享状态。这条线划清楚之后，插件崩了，从栈上能分出哪几层是C++、哪几层是脚本；宿主卡住，也不必怀疑是脚本改了它没让改的东西。

## 参考

- [《并发语言实现（一）：并发模型的选择》](https://blog.csdn.net/DLite/article/details/169451720)[https://blog.csdn.net/DLite/article/details/169451720](https://blog.csdn.net/DLite/article/details/169451720)
- [《并发语言实现（二）：锁与原子操作》](https://blog.csdn.net/DLite/article/details/169552814)[https://blog.csdn.net/DLite/article/details/169552814](https://blog.csdn.net/DLite/article/details/169552814)
- [《并发语言实现（三）：通道》](https://blog.csdn.net/DLite/article/details/169618102)[https://blog.csdn.net/DLite/article/details/169618102](https://blog.csdn.net/DLite/article/details/169618102)
- [《并发语言实现（四）：Future/Promise与多路等待》](https://blog.csdn.net/DLite/article/details/169735225)[https://blog.csdn.net/DLite/article/details/169735225](https://blog.csdn.net/DLite/article/details/169735225)
- [《并发语言实现（五）：定时器与调度器》](https://blog.csdn.net/DLite/article/details/169837599)[https://blog.csdn.net/DLite/article/details/169837599](https://blog.csdn.net/DLite/article/details/169837599)
- [《并发语言实现（六）：GC与多核》](https://blog.csdn.net/DLite/article/details/169937936)[https://blog.csdn.net/DLite/article/details/169937936](https://blog.csdn.net/DLite/article/details/169937936)
- [《并发语言实现（七）：并发与本地调用》](https://blog.csdn.net/DLite/article/details/170124784)[https://blog.csdn.net/DLite/article/details/170124784](https://blog.csdn.net/DLite/article/details/170124784)

## 附录：术语

遇到不熟悉的词可以先翻这里，跳过不影响主线。

1. **嵌入语言** ：把脚本运行时装进宿主进程，用API装载、执行、调用脚本，与子进程方式相对。
2. **重入求值** ：VM在操作中途回调用户代码形成的执行窗口，例如`toString`覆写、宿主回调。
3. **宿主** ：拥有进程和主循环的那一方。本地调用里指NLang的脚本运行时，嵌入里指C++的程序。

仓库地址：[github.com/dliting/nlang](https://github.com/dliting/nlang)
版本下载：[github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
