---
slug: auto-traps-in-cpp11
title: "Traps of auto in C++11"
date: 2012-06-13
series: C/C++ Programming
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/7658293
  date: 2012-06-13
translated: 2026-12-23
---

The `auto` keyword introduced in C++11, which deduces types automatically, is probably the most convenient and easiest-to-understand feature of the language. Yet even this simple feature has traps we need to watch out for.

## 1. Reference types are deduced as non-reference types

For example:

```cpp
void foo(void* arg) {
    if (arg) {
        auto big = *static_cast<MyBigClass*>(arg);
        // ...
    }
}
```

Here `auto big` is deduced as the value type (not a reference), causing a copy of `*arg`. To operate on the original object directly without copying, use a reference:

```cpp
auto& big = *static_cast<MyBigClass*>(arg);
```

## 2. Deduction of const iterators

For example:

```cpp
map<string, string> m;
for (auto i = m.begin(); i != m.end(); ++i) {
    cout << i->second << " is " << i->first << endl;
}
```

Note that the return type of `m.begin()` here is `iterator`, not `const_iterator`, because m is not const. C++11's `cbegin()` solves this problem: it returns a const iterator for a non-const container.

Additionally, for the sake of clarity you can add further qualifiers to auto. For example:

```cpp
const auto& s = sys.Setting();
```
