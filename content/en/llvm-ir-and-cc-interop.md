---
slug: llvm-ir-and-cc-interop
title: "Notes on Calling Between LLVM IR and C/C++ Functions"
date: 2015-03-07
series: Compilers
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/44118865
  date: 2015-03-07
translated: 2026-12-23
---

The following discussion is aimed primarily at LLVM 3.6.

## 1. Calling LLVM IR functions from C/C++

There are two main approaches.

**1. Call through `llvm::ExecutionEngine::runFunction()`.**

The problem: calling an `llvm::Function` directly is possible, but LLVM does not currently implement parameter passing for it — only the interface is provided — so we can only call functions with no parameters.

**2. Use `llvm::ExecutionEngine::getPointerToFunction()` to JIT-compile to native code and obtain a `void *` pointing to the C function.** This can then be cast to a suitable C/C++ function pointer and called.

The problem: LLVM compiles the instructions into ELF format rather than COFF, so loading them on Windows fails with the error `Incompatible object format`.

The fix is to append "-elf" to the system triple. See the [LLVM devel mailing-list discussion](http://comments.gmane.org/gmane.comp.compilers.llvm.devel/82330).

## 2. Calling C/C++ functions from LLVM IR

There are three main approaches.

**1. Declare the callee as a dynamically linked exported function; LLVM resolves and calls it automatically at execution time.**

This is the official, "standard" way.

The problem: functions in Windows executables are generally not exported, so they cannot be resolved through this mechanism.

The workaround is to register functions explicitly via `llvm::sys::DynamicLibrary::AddSymbol()`. When LLVM looks up an external function, it first searches the functions registered through AddSymbol, and only then falls back to system calls to look up symbols in the executable or in dynamic-link libraries.

**2. Use `llvm::ExecutionEngine::addGlobalMapping()` to register the C/C++ function pointer as a global variable inside LLVM.**

The advantage: the callee does not need to be declared as a DLL-exported function; knowing the function pointer is enough.

The problem: MCJIT's support for addGlobalMapping is incomplete, and at runtime it errors out. See the [related discussion on nabble](http://llvm.1065342.n5.nabble.com/Weird-problems-on-calling-an-external-function-from-MCJIT-on-Windows-mingw-td67478.html).

The workaround is the same as in 1: use AddSymbol().

**3. Resolve functions directly through a custom memory allocator.**

The principle is similar to addGlobalMapping; I have not verified this approach, but it would be worth experimenting with when time permits.
