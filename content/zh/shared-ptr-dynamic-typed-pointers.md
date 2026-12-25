---
slug: shared-ptr-dynamic-typed-pointers
title: "让std::shared_ptr变成动态类型指针"
date: 2012-09-23
series: C/C++编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/8010873
  date: 2012-09-23
---
C++11 中引入的 `shared_ptr` 封装了线程安全的共享指针技术，给开发人员带来了很大方便。然而，美中不足的是，`shared_ptr` 是基于模板的，其声明如下：

```cpp
template<class T>
class shared_ptr;
```

也许有些人会认为，强制类型转换可以解决这个问题。例如，我们有一个 MyClass 类的指针，可以通过如下方法放到 `shared_ptr<char>` 中：

```cpp
MyClass* p = new MyClass();
std::shared_ptr<char> spMy(reinterpret_cast<char*>(p));
```

为了解决这一问题，我们可以利用 `shared_ptr` 构造函数中的 Deleter 参数：

```cpp
template<class T, class Deleter>
shared_ptr(T* ptr, Deleter d);
```

再加上一些辅助设施，便能让 `shared_ptr` 支持"动态类型"指针。

我们的 Deleter 如下：

```cpp
template<class T>
struct MyDeleter
{
    inline void operator()(void* pData)
    {
        delete static_cast<T*>(pData);
    }
};

template<class T>
struct MyDeleter<T[]>
{
    inline void operator()(void* pData)
    {
        delete[] static_cast<T*>(pData);
    }
};
```

测试例子如下：

```cpp
using namespace std;

class MyClass
{
public:
    ~MyClass()
    {
        cout << "~MyClass() is called." << endl;
    }
};

int main()
{
    {
        cout << "test shared_ptr of MyClass" << endl;
        MyClass* p = new MyClass();
        std::shared_ptr<char> spSingle(reinterpret_cast<char*>(p), MyDeleter<MyClass>());
    }

    {
        cout << "test shared_ptr of MyClass array" << endl;
        MyClass* p = new MyClass[10];
        std::shared_ptr<char> spArray(reinterpret_cast<char*>(p), MyDeleter<MyClass[]>());
    }
    return 0;
}
```

此时，你会发现，不论是自定义类型，还是自定义类型数组，都可以用 `shared_ptr` 正确管理了。当然，为了使程序更完善，我们应该将 `shared_ptr` 封装起来，只暴露必要的接口，具体方法这里不再赘述。希望本文能起到抛砖引玉的作用 :)

(https://blog.csdn.net/DLite/article/details/8010873)
