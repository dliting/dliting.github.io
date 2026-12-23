---
slug: virtual-functions-in-constructors
title: "Never Call Virtual Functions in a Constructor"
date: 2009-11-03
series: Java
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/4762187
  date: 2009-11-03
translated: 2026-12-23
---

For a class hierarchy with inheritance, Java specifies the order in which member initialization (of non-static members) and constructors are executed:

1. initialize the parent's non-static members;
2. run the parent's constructor;
3. initialize the child's non-static members;
4. run the child's constructor.

So we seem able to sum up a simple rule: for one and the same object, its non-static members are initialized before the constructor runs.

Yet the output of the code below does not match that expectation.

```java
public abstract class Base {
    public Base() {
        doSomething();
    }

    protected abstract void doSomething();
}
```

```java
public class Derived extends Base {

    private String varChild = "CHILD";

    Derived() {
        super();
    }

    @Override
    protected void doSomething() {
        System.out.println("variable in derived: " + varChild);
    }

    public static void main(String args[]) {
        new Derived();
    }
}
```

The output is:

```text
variable in derived: null
```

not:

```text
variable in derived: CHILD
```

Here is why.

When the language was designed, "calling a virtual function from a constructor" was a dilemma:

- If the parent's version is called, that somewhat violates the definition of a virtual function.
- If the child's version is called, problems can arise: constructing a child object begins with the parent's constructor, and at that moment the child class has not been fully constructed — its members are not yet initialized — so calling into the child is clearly unsafe.

C++ chose the first option; Java chose the second.

Hence Scott Meyers' advice in Effective C++, Item 9: Never call virtual functions during construction or destruction.

For more discussion, see this article (in Chinese):

http://www.crazyjava.org/Article/java/102.html
