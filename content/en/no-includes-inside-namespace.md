---
slug: no-includes-inside-namespace
title: "Don't Include Files Inside a Namespace Definition"
date: 2011-06-17
series: C/C++ Programming
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/6552748
  date: 2011-06-17
translated: 2026-12-23
---

Today, while writing a C++ program, I hit a bug caused by including a file inside a namespace; it took quite a while to track down, so I am recording it here.

The simplified program fragment is below, where a.h and a.inl are the header file and the inline-function definition file respectively.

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

After compiling, the function `foo()` ends up with two different declarations:

1. `myns::foo();`
2. `myns::myns::foo();`

and the first one has no definition, which leads to a link failure.

The reason is that a.inl is included inside `namespace myns { ... }`, while the definition in a.inl itself carries the `myns::foo()` prefix — so the function actually defined becomes `myns::myns::foo()`, which does not match the `myns::foo()` declared in the header.

One workaround is to drop the namespace prefix from the definitions in a.inl, but that makes the definition ambiguous, since it then relies on an implicit namespace.

So the best rule is: within the scope of a namespace definition, do not include other files. If an include is needed, put it outside the namespace.
