---
slug: mixing-return-and-yield-in-python
title: "Don't Mix return and yield in the Same Python Function"
date: 2024-04-30
series: Python Programming
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/138349330
  date: 2024-04-30
translated: 2026-12-23
---

Today I had a Python program that, simplified, looked roughly like this:

```python
import random

def do_something():
    print("do_something() is called")
    some_list = [1, 123, 500, 2]
    for item in some_list:
        yield item

def foo():
    r = random.random()
    print(f"r = {r}")
    if r > 0.1:
        return do_something()
    else:
        yield 0

def bar():
    results = foo()
    print(f"Results type: {type(results)}")
    for item in results:
        print(item)

bar()
```

The output was:

```text
Results type: <class 'generator'>
r = 0.240407787079716
```

As you can see, `do_something()` was never called at all.

The root cause: mixing return and yield in the same function does lead to unintuitive behavior. In `foo()`, when r > 0.1, it looks as though `do_something()`'s iterator is being returned — but because foo contains a yield statement, the entire function is treated as a generator function. The caller of `foo()` therefore receives a generator object (a generator whose every element is itself a generator, not the expected numbers) rather than directly receiving the iterator returned by `do_something()`. This can cause the caller to run into unexpected behavior when processing the return value.

So the right practice is to use either return or yield uniformly within a function, never mixing the two.

If you settle on yield, the caller must iterate, like this:

```python
def foo():
    r = random.random()
    print(f"r = {r}")
    if r > 0.1:
        for item in do_something():
            yield item
    else:
        yield 0
```

If you settle on return, wrapping the yield statement in a return-like form to reduce code duplication is a nice idea. Here's how:

```python
def yield_once(value):
    yield value

def foo():
    r = random.random()
    print(f"r = {r}")
    if r > 0.1:
        return do_something()
    else:
        return yield_once(0)
```

Both revisions above produce the expected result:

```text
r = 0.8093101114456676
Results type: <class 'generator'>
do_something() is called
1
123
500
2
```
