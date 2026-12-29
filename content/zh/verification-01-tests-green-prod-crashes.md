---
slug: verification-01-tests-green-prod-crashes
title: "程序验证基础（一）：测试边界与全称命题"
date: 2026-12-28
series: 程序验证基础
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173204630
  date: 2026-12-28
---
一个只有一行代码的分页函数，跑了一百万次随机测试都没出错。换一组输入，它却把四十多亿条记录算成了零页。这样的用例该怎么找？

要让测试发现错误，得同时解决两个问题。**哪些输入会触发错误？拿到结果以后，又凭什么判断它错了？** 本篇用分页计算说明，怎样从业务需求中提炼出一条既能用来测试、也能用来证明的正确性条件。

## 一、多一条记录，少了二十多亿页

总记录数为`total`，每页最多放`page_size`条。最后一页即使没装满也算一页，没有记录时返回0。常见的写法是先给总数加上`page_size - 1`，再做整数除法。

假设两个参数都是32位无符号整数，每页容量至少为1。Python整数本身不会在32位处溢出，下面用`& MASK`只保留低32位，模拟无符号整数的回绕。

```python
MASK = (1 << 32) - 1

def page_count(total, page_size):
    return ((total + page_size - 1) & MASK) // page_size
```

接口允许传入整个32位无符号整数范围内的总数。写测试时，我们按日常业务规模，把总数限定在一万以内，每页最多一千条，在这个范围内随机生成一百万组输入。为了独立计算期望值，测试用`divmod`求出能装满多少页，再看有没有剩余记录。

```python
from random import Random

rng = Random(42)
for _ in range(1_000_000):
    total = rng.randint(0, 10_000)
    page_size = rng.randint(1, 1_000)
    full, rest = divmod(total, page_size)
    assert page_count(total, page_size) == full + (rest != 0)
```

一百万次检查全部通过。现在把每页容量固定为2，比较总记录数相差1的两次调用。

| 总记录数 | 正确页数 | 实际返回值 |
|---:|---:|---:|
| 4,294,967,294 | 2,147,483,647 | 2,147,483,647 |
| 4,294,967,295 | 2,147,483,648 | 0 |

第二次调用时，除法前的分子恰好是2³²。它的低32位全是0。正确页数完全可以用32位无符号整数表示，出错的是中间结果。

## 二、随机测试遗漏了哪些输入

把32位无符号整数的最大值记为`M = 2³² - 1`。测试中分子的最大值只有`10,000 + 1,000 - 1 = 10,999`。只要生成器的范围不变，再跑一亿次也碰不到回绕。

那么，专门测一下0、1和最大值就够了吗？把分子超出表示范围的条件写下来，边界就清楚了。

```text
total + page_size - 1 > M
```

这里按数学整数计算。等价地说，给定每页容量后，最后一个能算对的总数是`M - (page_size - 1)`。容量从2改成100，出错的起点就从`M`提前到了`M - 98`。

![输入平面中的斜线把正确区和回绕区分开。固定每页容量，沿水平方向取边界两侧相邻的总数，就能构造一对测试用例。](/assets/img/verification-01-tests-green-prod-crashes/fig-01-two-questions.png)

*图1　分页公式的回绕边界取决于两个参数，右侧放大了每页100条时的两个相邻输入*

如果两个参数各自在完整的合法范围内独立均匀取样，落入图中回绕区的概率接近一半。这个错误很容易被这样的随机测试发现。先前的一百万次测试之所以全部通过，原因就在于生成器只覆盖了左下角极小的一块区域。

实际测试时，可以根据这个关系构造输入。每页容量为1时，分子就是总记录数，不会回绕。容量大于1时，先算出边界，再测试边界本身和紧邻的下一个合法值。例如每页100条，就测`M - 99`与`M - 98`。做边界值分析（boundary value analysis）时，除了单个参数的上下限，**参数之间的关系也会形成边界。**

## 三、怎样判断页数正确

现在有了能触发错误的输入。如果测试用下面这条断言检查结果，会发生什么？

```python
total, page_size = MASK, 2
pages = page_count(total, page_size)
assert pages == ((total + page_size - 1) & MASK) // page_size
```

断言通过了。等号两边都把分子截成了0。测试领域把判定结果对错的依据称为**测试预言**（test oracle）。开头的`divmod`能识别这个错误，关键就在于它没有重复被测代码中那次可能回绕的加法。

如果不想再写一遍分页算法，还能怎样判断？可以直接从分页的需求出发。

假设有10条记录，每页3条。只要求"所有页面能装下全部记录"，4页、5页甚至100页都能通过。还缺一个条件，少一页就装不下了。两条合在一起，就能唯一确定正确页数。

```python
def valid_count(total, page_size, pages):
    return (pages - 1) * page_size < total <= pages * page_size
```

右边保证装得下，左边保证页数最少。总数为0时，代入`pages = 0`得到`-page_size < 0 <= 0`，同样成立。

这里特意保留了Python的整数精度。若校验时也用32位无符号运算，零页减一会回绕，页数与容量相乘也可能溢出。

## 四、从测试用例到全称命题

有了`valid_count`，就可以把它放进前面的随机测试循环，逐组检查返回值。这样只需说明正确结果应当满足什么性质，不必为每组输入预先列出答案。

2000年，Koen Claessen和John Hughes在介绍Haskell测试工具QuickCheck的论文中，展示了如何用程序写出性质，再由工具生成输入、检查性质。这种方法通常称为**基于性质的测试**（property-based testing）。输入生成器和性质可以分别改进，例如保留同一个`valid_count`，就能交替测试常用输入和边界附近的输入。

同一条性质也能作为程序证明的目标。只需把它适用的范围明确写出来。

> 对所有满足`0 ≤ total ≤ M`、`1 ≤ page_size ≤ M`的整数，令`pages = page_count(total, page_size)`，都有`valid_count(total, page_size, pages)`成立。

这种对范围内每个取值都作出断言的陈述，称为**全称命题**（universal statement）。要推翻它，开头那一组返回0的输入就够了。要证明它，抽查再多用例，只要还有未经检查的输入，就得有理由说明那些输入也满足要求。

## 五、换一种算法，怎样确信它正确

既然问题出在加法，不妨先做除法。

```python
def page_count_fixed(total, page_size):
    full, rest = divmod(total, page_size)
    return full + (rest != 0)
```

这正是开头测试采用的算法。要判断它是否适用于全部合法输入，可以从整数除法的定义出发。把商记为`q`，余数记为`r`，每页容量记为`s`，那么`total = q × s + r`，并且`0 ≤ r < s`。

- 若`r = 0`，返回`q`页恰好装满，少一页的容量就小于总数。
- 若`r > 0`，`q`页装不下剩余的`r`条记录，而`r < s`，所以再加一页就够了。

加一会不会又回绕？只有存在余数时才会加一。这时`q + 1 ≤ q × s + r = total ≤ M`，所以即使用32位无符号整数保存页数也不会溢出。

1972年，Dijkstra在图灵奖演讲《谦卑的程序员》中谈到，测试善于揭示缺陷，却不能靠抽样确认缺陷不存在。分页函数的输入虽然有限，穷举也能检查全部组合，但这里有近2⁶⁴组输入。按余数是否为零分成两种情况，就能解释为什么新算法对每一组都成立。

在Python里，可以直接用`assert valid_count(total, page_size, pages)`检查返回值。如果直接把这条断言写进函数，是否就能获得同样的保证？下一篇从这里讲起。

## 延伸阅读

- Dijkstra，[The Humble Programmer](https://www.cs.utexas.edu/~EWD/ewd03xx/EWD340.PDF)，1972年图灵奖演讲。
- Claessen与Hughes，[QuickCheck: A Lightweight Tool for Random Testing of Haskell Programs](https://doi.org/10.1145/357766.351266)，2000年。
