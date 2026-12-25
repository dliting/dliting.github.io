---
slug: posix-aio-act
title: "用POSIX AIO实现ACT"
date: 2011-05-16
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/6424967
  date: 2011-05-16
---
异步完成令牌（Asynchronous Completion Token，ACT）常用来在异步 IO 中传递用户自定义参数。例如，在多路 IO 复用/解复用的时候，我们可以在 ACT 中存放异步调用发起者的信息，在操作完成时便于定位最初的调用者。

为传递异步调用的环境信息，Windows 平台提供了 I/O 完成端口，POSIX 提供了 `aiocb`（Asynchronous I/O control block）。但 `aiocb` 中并没有专门的字段来存放用户自定义信息。因此，在早期的 ACE 框架中，只有 Windows 平台支持 ACT。

下面代码摘自 Linux 2.6.18（原截图已失效，以下为 `struct aiocb` 的还原示意）：

```c
struct aiocb {
    int aio_fildes;          /* 文件描述符 */
    int aio_lio_opcode;      /* LIO 操作码 */
    int aio_reqprio;         /* 请求优先级 */
    volatile void *aio_buf;  /* 缓冲区地址 */
    size_t aio_nbytes;       /* 传输字节数 */
    struct sigevent aio_sigevent;
    /* 内核内部字段 ... */
    /* 结构末尾的 32 字节未被系统使用 */
};
```

可以发现，`aiocb` 的最后 32 字节未被系统使用，因此我们可以利用这些字节存放用户自定义信息。通常我们最多传递一个地址指针，32 字节足够了。新版 ACE 框架中的 `ACE_POSIX_Asynch_Result` 正是利用了这一特性，从 `aiocb` 派生并扩展其特性（还原示意）：

```cpp
class ACE_POSIX_Asynch_Result : public aiocb {
    // ...
    // act_ 字段利用 aiocb 末尾未使用的空间存放 ACT 信息
};
```

上述代码中的 `act_` 字段实现了用 `aiocb` 存放 ACT 信息。调用 `aio*` 系列函数时，只要传递 `ACE_POSIX_Asynch_Result` 对象即可。

(https://blog.csdn.net/DLite/article/details/6424967)
