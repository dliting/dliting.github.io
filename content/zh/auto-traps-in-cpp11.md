---
slug: auto-traps-in-cpp11
title: "C++11中的auto陷阱"
date: 2012-06-13
series: C/C++编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/7658293
  date: 2012-06-13
---
C++11 中引入的 auto 关键字自动推导类型特性，可能是最方便也最容易理解的特性了。然而，即使是这个简单特性，也有陷阱，需要我们使用时注意。

## 1、引用类型被推导为非引用类型

例如：

```cpp
void foo(void* arg) {
    if (arg) {
        auto big = *static_cast<MyBigClass*>(arg);
        // ...
    }
}
```

这里 `auto big` 会推导出值类型（非引用），导致对 `*arg` 进行一次拷贝。若想避免拷贝、直接操作原对象，应使用引用：

```cpp
auto& big = *static_cast<MyBigClass*>(arg);
```

## 2、常量迭代器的推导

例如：

```cpp
map<string, string> m;
for (auto i = m.begin(); i != m.end(); ++i) {
    cout << i->second << " is " << i->first << endl;
}
```

注意，`m.begin()` 返回类型是 `iterator`，而不是 `const_iterator`，因为这里的 m 并不是 const。C++11 中的 `cbegin()` 能够解决这个问题，它返回 non-const 容器的 const 迭代器。

另外，为明确起见，也可以给 auto 加入更多限定修饰。例如：

```cpp
const auto& s = sys.Setting();
```

(https://blog.csdn.net/DLite/article/details/7658293)
