---
slug: llvm-ir-and-cc-interop
title: "LLVM IR和C/C++函数相互调用时的注意事项"
date: 2015-03-07
series: C/C++编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/44118865
  date: 2015-03-07
---
以下叙述主要针对 LLVM 3.6。

## 一、从 C/C++ 调用 LLVM IR 函数

主要有两种办法。

**1、通过 `llvm::ExecutionEngine::runFunction()` 调用。**

存在的问题：可以直接调用 `llvm::Function`，但目前 LLVM 项目没有实现参数传递，只提供了接口，因此我们只能调用无参函数。

**2、通过 `llvm::ExecutionEngine::getPointerToFunction()` 即时编译为本机代码，并获得一个指向 C 函数的 `void *` 指针。** 然后，可以将其转换为合适的 C/C++ 函数指针进行调用。

存在的问题：LLVM 指令被编译为 ELF 格式，而不是 COFF 格式，导致在 Windows 平台加载时报错 `Incompatible object format`。

为解决这一问题，需要在系统三元组（Triple）后加 "-elf"。参见 [LLVM devel 邮件列表讨论](http://comments.gmane.org/gmane.comp.compilers.llvm.devel/82330)。

## 二、从 LLVM IR 调用 C/C++ 函数

主要有三种办法。

**1、将被调用函数声明为动态链接导出函数，LLVM 自动在执行时解析并调用。**

这是官方"标准"的做法。

存在的问题：Windows 平台可执行文件中的函数一般不会被导出，不能通过这一机制解析。

解决办法是，通过 `llvm::sys::DynamicLibrary::AddSymbol()` 显式注册函数。LLVM 在查找外部函数时，首先查找通过 AddSymbol 注册的函数，然后才通过系统调用查找可执行文件或动态链接库中的符号。

**2、通过 `llvm::ExecutionEngine::addGlobalMapping()` 将被调用的 C/C++ 函数指针注册为 LLVM 中的全局变量。**

这样做的好处是，被调用函数不需要声明为动态链接库的导出函数，只要知道函数指针就可以。

存在的问题：MCJIT 对 addGlobalMapping 的支持不完善，实际运行时会报错。参见 [nabble 上的相关讨论](http://llvm.1065342.n5.nabble.com/Weird-problems-on-calling-an-external-function-from-MCJIT-on-Windows-mingw-td67478.html)。

解决办法同 1，通过 AddSymbol() 来实现。

**3、通过自定义的内存分配器来直接解析函数。**

原理同 addGlobalMapping 类似，这一方法我没有验证，有空可以试验一下。

(https://blog.csdn.net/DLite/article/details/44118865)
