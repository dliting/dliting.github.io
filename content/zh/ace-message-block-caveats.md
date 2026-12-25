---
slug: ace-message-block-caveats
title: "ACE_Message_Block的使用注意事项"
date: 2011-02-12
series: C/C++编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/6180283
  date: 2011-02-12
---
`ACE_Message_Block` 是 ACE 中消息传输的基本数据结构，声明在 `ace/Message_Block.h` 中。`ACE_Message_Block` 看似只提供了操作单个数据缓冲区的接口，其实其实现比较复杂，使用时也必须了解其限制。

## 1、数据结构

首先，多个 `ACE_Message_Block` 可以按照两种方式组成链表，类似于 4.4BSD-lite 实现网络协议栈中的 mbuf 结构。

1. 使用 `next` 和 `prev` 方法提供的双向链表，常用于构建多个消息组成的消息队列。
2. 使用 `cont` 方法提供的单向链表，用于扩展一个消息块的容量。并且，与获取单个消息块信息相对应，还提供了一些方便获取整个消息块链信息的接口，例如与 `size` 对应的 `total_size`、与 `capacity` 对应的 `total_capacity` 等。

通过上述两种链表，使得 `ACE_Message_Block` 可以同时在"横向"和"纵向"扩展。

## 2、对缓冲区的封装

对于原始字节缓冲区的封装，`ACE_Message_Block` 分为两个层次来抽象和实现，即 `ACE_Message_Block` 和 `ACE_Data_Block`。

`ACE_Data_Block` 封装了原始字节缓冲区的操作，主要是对原始缓冲区的引用计数、深拷贝/浅拷贝、共享数据锁策略等。

`ACE_Message_Block` 封装了对 `ACE_Data_Block` 的操作，主要是对 `ACE_Data_Block` 的引用计数、深拷贝/浅拷贝、共享数据锁策略等。此外，`ACE_Message_Block` 还提供前面说到的两种链接机制。

## 3、内存管理

由于要用于各种场景，`ACE_Message_Block` 的内存管理比较复杂，包括：两种管理策略，即引用计数和非引用计数方式；三种分配器，在 `ACE_Message_Block`、`ACE_Data_Block` 和原始字节缓冲区三个层面上，可以分别指定不同的内存分配器；不同的共享锁策略；不同的缓冲区来源，可以直接用内置分配器分配，也可以用外部指定缓冲区来初始化。下面是一些例子。

| 操作 | 引用计数 | 非引用计数 |
|---|---|---|
| 构造 | 使用分配器分配内存 | 传入外部缓冲区指针 |
| 复制 | `duplicate` | `copy` |
| 释放 | `release` | `delete`（或相应的内存回收函数） |

由于 `ACE_Message_Block` 在一个类的接口中提供了如此多的使用方式，使得各种用法间很容易混淆，进而容易造成误用。因此，一般推荐的用法是：分配时通过内存分配器，采用动态内存分配的方式（而非直接创建在栈上）；复制时使用引用计数的方式。

## 4、与 ACE_CDR 配合使用

`ACE_CDR_Input` 和 `ACE_CDR_Output` 用于对字节解编和整编，它要求被解编的数据按 8 字节边界对齐。但 `ACE_Message_Block` 不提供任何字节对齐保证，所以与 `ACE_CDR_*` 共同使用时，应该使用 `ACE_CDR::mb_align()` 强制对齐。

虽然 ACE 自称是为了解决平台和语言中的"偶发复杂性"问题，但经过使用和阅读代码，才发现 `ACE_CDR_Input` 和 `ACE_CDR_Output` 其实引入了不少偶发复杂性，使得编程很容易出错。例如：

1. `ACE_CDR_Output` 构造时会在内部调用 `ACE_CDR::mb_align(x)` 方法进行字节对齐，但 `ACE_Input_CDR` 构造前要求程序员自己对齐。
2. `ACE_CDR_Output` 支持 `ACE_Message_Block` 链，但 `ACE_Input_CDR` 不支持。
3. 从 `ACE_Message_Block` 构造 `ACE_CDR_Output` 时，不会复制 `rd_ptr` 和 `wr_ptr` 位置；但 `ACE_Input_CDR` 会这么做。
4. 从栈上的 `ACE_Message_Block` 构造 `ACE_CDR_*` 时会深拷贝；从堆上的 `ACE_Message_Block` 构造 `ACE_CDR_*` 时，只会浅拷贝。

总之，`ACE_CDR_*` 实现得不太好，是个充满陷阱的机制。

(https://blog.csdn.net/DLite/article/details/6180283)
