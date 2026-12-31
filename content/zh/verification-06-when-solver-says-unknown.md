---
slug: verification-06-when-solver-says-unknown
title: "程序验证基础（六）：怎样判断验证结果是否可信"
date: 2027-01-01
series: 程序验证基础
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173358082
  date: 2027-01-01
---
把同一条验证条件交给Z3求解20次，18次超时，另外两次却得到了确定的答案。那两次的结果还可信吗？

本篇用一个8位整数加一的例子，先看时限如何影响求解，再比较几次同样返回`unsat`的查询。有的证明了我们想验证的性质，有的却连最容易出错的输入都没检查到。

## 一、同一个问题，两种答复

假设`x`是8位无符号整数，加法溢出时回绕。要证明`x < 255`时加一不会回绕，可以向求解器提交一条反例查询。有没有一个小于255的输入，加一后的值反而小于或等于原值？

用Python运行下面的代码，需要先安装`z3-solver`。其中`ULT`和`ULE`分别表示无符号的小于和小于等于。第一次查询不设时限，接下来20次每次限时1毫秒，每次都新建一个求解器。

```python
from collections import Counter
from z3 import BitVec, Solver, ULT, ULE, unknown

x = BitVec("x", 8)
bad = ULE(x + 1, x)

def check(limit_ms):
    s = Solver()
    if limit_ms is not None:
        s.set(timeout=limit_ms)
    s.add(ULT(x, 255), bad)
    r = s.check()
    if r == unknown:
        return f"unknown ({s.reason_unknown()})"
    return str(r)

print(check(None))
print(Counter(check(1) for _ in range(20)))
```

下面是一次实测结果（Python 3.13，z3-solver 5.5.0）。

```text
unsat
Counter({'unknown (timeout)': 18, 'unsat': 2})
```

不设时限时，Z3返回`unsat`，表示满足全部约束的输入不存在。限时后有两次也得到了这个答案，其余18次返回`unknown`。调用`s.reason_unknown()`得到的原因是`timeout`，即求解超时。

在同一台机器上复跑这段脚本，20次中有12次超时、8次返回`unsat`。读者也可能看到全部完成或全部超时。不过，这条性质可以直接核对。输入最大是254，加一最多得到255，不会回绕。**时限影响的是这次能否完成判定，命题本身的真假并没有改变。**

![同一条反例查询，不设时限时得到unsat。限时1毫秒的20次实测中，2次得到unsat，18次超时未判定。](/assets/img/verification-06-when-solver-says-unknown/fig-06-three-valued.png)

*图1　第一次实验中，18次限时查询没有完成判定，另外两次的答复与不设时限时一致*

假如同一条查询一次返回`unsat`，另一次却返回`sat`，才真的出现了矛盾。`sat`表示存在满足全部约束的取值，和`unsat`互相排斥。遇到这种情况，先核对两次提交的公式、变量类型和前提是否完全相同。

## 二、不限时就能得到答案吗

对于8位无符号整数加一的问题，即使没有更好的办法，穷举256个值也能得出结论。换成取值无界的数学整数，穷举就不一定管用了。

例如，想知道一个等式对所有整数是否都成立，逐个代入，找到反例就可以停下来。可是，如果等式确实恒成立，这种搜索永远不会结束。此时换成代数推导，也许几步就能证明它。

求解器处理含有"对所有"这类量词的公式时，也可能只选出一部分取值来推理。若这些信息不足以判定公式，现有方法又无法继续，工具就可能在时限用完之前返回`unknown`。这种方法对所处理的公式缺少完备性保证，即使延长时限也未必有用。

如果不断改进算法，能否保证每个问题最终都有答案？

1900年，Hilbert在他的第十个问题中问道，有没有一种算法，能在有限时间内判断任意整系数多项式方程是否有整数解？

1970年，Yuri Matiyasevich在Martin Davis、Hilary Putnam和Julia Robinson的工作基础上，证明了这样的通用算法不存在。用计算理论的术语说，这个问题**不可判定**（undecidable）。

这里的"不可判定"说的是一整类问题。例如`x² + y² = 3`也属于这类方程，却很容易判断它没有整数解。偶数的平方除以4余0，奇数的平方除以4余1。两个平方相加，除以4的余数只能是0、1或2，不可能是3。

因此，一次超时只能说明这次求解没能在时限内完成。换一种推理方法也许很快就有答案。反过来，知道一类问题不可判定，也不能据此推断某条查询为什么超时。

## 三、两次无解，证明了什么

假设函数入口要求`x < 255`，内部有个分支只在`x == 255`时执行。分支里有一条断言，要求加一后的无符号数比原值大。工具可以证明这条断言不会失败。可255加一明明会回绕到0，证明是怎么通过的？

把验证拆成两次查询，原因就清楚了。第一次只提交执行到这里必须满足的前提，检查有没有这样的输入。第二次保留前提，再加上违反断言的条件，检查其中有没有反例。

```python
from z3 import BitVec, Solver, ULT, ULE, And, sat, unknown

x = BitVec("x", 8)
bad = ULE(x + 1, x)

def inspect(pre):
    s = Solver()
    s.add(pre)
    first = s.check()
    if first == unknown:
        print("precondition:", s.reason_unknown())
        return
    s.add(bad)
    second = s.check()
    if second == sat:
        print(first, second, s.model())
    elif second == unknown:
        print(first, second, s.reason_unknown())
    else:
        print(first, second)

inspect(ULT(x, 255))
inspect(And(ULT(x, 255), x == 255))
inspect(ULE(x, 255))
```

运行这段代码，三组前提分别得到以下结果。

```text
sat unsat
unsat unsat
sat sat [x = 255]
```

| 执行到断言处的前提 | 前提有解吗 | 有反例吗 |
|---|---|---|
| `x < 255` | 有，0到254 | 没有 |
| `x < 255`且`x == 255` | 没有 | 没有 |
| `x ≤ 255` | 有，0到255 | 有，`x = 255` |

第一行的`unsat`说明0到254这255个输入都不会触发断言失败。第二行没有任何合法输入能进入分支。即使把分支内的断言换成`assert false`，反例查询仍然无解。这就是**空真**（vacuous truth）。

第三行放宽了前提，255成为合法输入，求解器就找到了反例。假如我们原本想验证处理255的分支，第二行的前提检查就提醒我们，入口条件排除了想检查的情况。如果这个分支本来就不该执行，那么证明它不可达本身就有价值。

## 四、前提有解，为什么还会漏掉错误

第三行的`ULE(x, 255)`允许全部256个输入。既然无符号整数不会小于0，把前提换成`x >= 0`，还能发现同一个反例吗？在上一段代码末尾追加这一行，观察新增的输出。

```python
inspect(x >= 0)
```

```text
sat unsat
```

满足前提的输入确实存在，反例却消失了。

原因在于Z3的位向量比较。位向量保存的是一串二进制位，究竟按有符号数还是无符号数解释，由比较运算决定。Z3的Python接口把`x >= 0`解释为有符号比较。8位位向量中，最高位为1的那些值都被当作负数，整个前提只保留了无符号值0到127。

比如二进制的`11111111`按无符号解释是255，按有符号解释却是−1。它恰好被`x >= 0`挡在了外面。

![原本要检查0到255的所有输入，有符号比较却只选中0到127，漏掉了唯一会回绕的输入255。](/assets/img/verification-06-when-solver-says-unknown/fig-06-verification-scope.png)

*图2　两种写法都能找到合法输入，覆盖的范围却相差一半*

要检查全部256个值，可以直接用`inspect(True)`，因为`BitVec("x", 8)`已经限定了位宽。此时输出又回到`sat sat [x = 255]`。

一份验证报告从需求到结论，至少经过三步。先确定要保证的性质和适用范围，再把程序行为和这些要求翻译成约束，最后由求解器判断约束是否有解。每一步都可能引入偏差。

有些求解器能够输出不可满足性证明，供独立的检查器复核最后一步。即使检查器确认推导完全正确，也发现不了这里误用的比较运算，因为那128个输入在提交查询之前就已经被排除了。

## 五、怎样处理验证结果

在`inspect`的输出中，第一列的`sat`说明前提有解，第二列的`sat`却意味着找到了违反性质的取值。记录求解结果时，还得记下它回答的是哪个问题。

如果要把反例查询接入自动构建流程，可以这样处理三种答复。

| 求解结果 | 接下来检查什么 |
|---|---|
| `sat` | 读取模型，分清外部输入和中间值。用实际输入运行程序，核对执行结果与模型是否一致 |
| `unsat` | 确认前提是否可满足，再用边界值检查约束是否排除了本应覆盖的输入 |
| `unknown` | 记录未判定的原因。若是超时，可放宽时限重试。改写约束时，检查是否仍覆盖原问题 |

代码里直接比较`check()`的返回值，比在日志里搜索`"unsat"`可靠。日志可能混有多次查询的输出。即使只跑一条查询，脚本若只在找到反例时返回失败，超时后照常退出，流水线也可能把未完成的检查显示为通过。

如果发布条件要求某项性质已经得到证明，那么`unknown`就不能放行。它表示证明尚未完成，至于代码是否有错，仍然没有答案。保留实际查询、求解器版本、资源限制和耗时，日后才能区分到底是公式变了，还是同一条公式这次没有算完。

回到开头，18次超时并不削弱另外两次得到的`unsat`。但要发现第四节误写的`x >= 0`，重复求解同一条公式就无济于事了。更有用的做法是直接检查边界值能否通过前提。

```python
from z3 import BitVec, Solver, ULE

x = BitVec("x", 8)
for pre in (ULE(x, 255), x >= 0):
    s = Solver()
    s.add(pre, x == 255)
    print(s.check())
```

```text
sat
unsat
```

这一次，`unsat`恰好暴露了问题。按需求必须检查的255，根本进不了第二个前提限定的范围。

下一篇从一组简单的不等式讲起，看看求解器怎样从几个条件之间的矛盾推出无解。

## 延伸阅读

- [Z3官方指南：位向量与有符号、无符号运算](https://microsoft.github.io/z3guide/programming/Z3%20Python/Introduction/#machine-arithmetic)。
- [Z3 Python接口：Solver](https://z3prover.github.io/api/html/classz3py_1_1_solver.html)，可查阅`check()`、`model()`与`reason_unknown()`。
- Bjorn Poonen，[Hilbert's Tenth Problem](https://math.mit.edu/~poonen/slides/h10.pdf)，介绍Hilbert第十问题及其历史。
