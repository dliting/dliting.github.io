---
slug: no-includes-inside-namespace
title: "不要在namespace定义内包含文件"
date: 2011-06-17
series: C/C++编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/6552748
  date: 2011-06-17
---
今天在写 C++ 程序时，有一个有关命名空间中包含文件引发的 bug，花费了好大一会儿才找到原因，特此记录。

简化后的程序片段如下，其中 a.h 和 a.inl 分别是头文件和内联函数定义文件。

```cpp
// a.h
namespace myns {
    int foo();
    #include "a.inl"
}
```

```cpp
// a.inl
inline int myns::foo() {
    return bar();
}
```

编译后，函数 `foo()` 将出现两个不同的声明：

1. `myns::foo();`
2. `myns::myns::foo();`

且第 1 个函数没有定义，将导致链接失败。

这是因为 a.inl 被包含在 `namespace myns { ... }` 内部，而 a.inl 中又写了 `myns::foo()` 前缀，于是实际定义的函数变成了 `myns::myns::foo()`，与头文件中声明的 `myns::foo()` 不匹配。

一种解决办法是去掉 a.inl 文件中定义的命名空间前缀，但这么做会导致定义不明确，使用了隐含的命名空间。

所以最好的办法是：在命名空间的声明范围内，不要包含其他文件。如果需要包含文件，应该放到命名空间外面。

(https://blog.csdn.net/DLite/article/details/6552748)
