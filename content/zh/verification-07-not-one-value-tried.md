---
slug: verification-07-not-one-value-tried
title: "程序验证基础（七）：不等式消元与无解证明"
date: 2027-01-02
series: 程序验证基础
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173391997
  date: 2027-01-02
---
测试始终进不了一个分支，怎样判断是测试用例没选好，还是根本没有输入能同时满足沿途的条件？

本篇用一个不可达分支介绍**傅里叶–莫茨金消元法**（Fourier–Motzkin elimination）。它把涉及多个变量的不等式逐步化成只含常数的不等式。我们会手算一遍，再用Python实现这个过程，最后看看怎样用四个数复核无解的结论。

## 一、怎样证明一个分支不可达

假设程序先检查两个输入之间的关系，再根据`x`的大小决定是否执行`work()`。为了单独看清不等式之间的关系，本篇伪代码中的`x`和`y`都按实数解释，算术运算精确，没有整数回绕和浮点舍入。

```text
if x >= 0 and y >= 2*x + 1 and x + y <= 7:
    if 2*x >= 5:
        work()
```

先只看外层条件。既然`y`至少是`2x + 1`，那么`x + y`至少是`3x + 1`。而外层条件还规定`x + y ≤ 7`，所以`3x + 1 ≤ 7`，也就是`x ≤ 2`。

内层条件却要求`x ≥ 2.5`。可见，无论传入什么值，程序都不会调用`work()`。

刚才的推理有个细节，虽然程序检查了两个变量，我们却没给任何一个变量选过具体的值。推导出`x ≤ 2`以后，甚至不需要再提到`y`。总所周知，这种从一组约束中消去变量的过程，就叫**消元**（elimination）。

## 二、消去一个变量，保留了什么

如果只想判断这个分支能否执行，找到刚才的矛盾已经足够。要把消元写成通用算法，还得回答另一个问题。消去`y`后得到的范围`0 ≤ x ≤ 2`，会不会包含某个根本找不到合适的`y`的值？

把外层条件中涉及`y`的两条不等式写在一起，就能看清这个问题。

```text
2x + 1 ≤ y ≤ 7 − x
```

给定一个`x`，只要左端不超过右端，就能从中选出一个`y`。例如，`x = 1`时，`y`可以取3到6之间的任意实数。到了`x = 2`，上下界都等于5，仍有一个值可选。再往右走，下界超过了上界，就找不到这样的`y`了。

![外层条件围成一个三角形，三个顶点为(0,1)、(0,7)和(2,5)。在x等于1处，y可以从3取到6，整个三角形在x轴上的投影为闭区间0到2。](/assets/img/verification-07-not-one-value-tried/fig-07-projection.png)

*图1　消去y后，留下的恰好是能通过外层检查的所有x*

图中满足全部外层条件的点组成**可行域**（feasible region）。把每个点沿竖直方向投到`x`轴上，所得的区间就是可行域在这条轴上的**投影**（projection）。

从程序员的角度看，如果只知道`x`，消元后的约束就能回答"是否存在某个`y`能让外层条件成立"。这里的"存在"不能省略。例如`x = 1`落在投影内，配上`y = 4`能通过检查，配上`y = 7`却通不过。

## 三、为什么要把上下界两两配对

只有一个上界和一个下界时，比较一次就够了。要是有两条下界和两条上界呢？

```text
x ≥ 1       x ≤ 3
x ≥ 5       x ≤ 8
```

按行检查，`1 ≤ 3`和`5 ≤ 8`都成立。两行合起来却要求`x`既不小于5，又不大于3。只检查同行的条件就会漏掉这个矛盾。

这里的界都是常数，直接比较最大的下界和最小的上界就行。消去多个变量中的一个时，上下界往往还含有其他变量。例如`y ≥ x`和`y ≥ 2 − x`，哪条下界更大，要看`x`在1的哪一侧。

傅里叶–莫茨金消元法把每条下界都与每条上界配对，要求下界不超过上界。这样做之所以可行，有两个方向的理由。

- 如果原约束有解，在这组解中，每条下界都不超过变量的实际值，每条上界都不小于它。因此，配对得到的条件必然全部成立。
- 反过来，若其余变量的取值满足保留下来的约束和所有配对条件，最大的下界就不会超过最小的上界。取最大的下界作为被消去变量的值，就能同时满足两侧要求。

如果只有下界，取最大的下界即可。只有上界时同理。与这个变量无关的约束始终要保留，例如第一节的`x ≥ 0`。

以上推理针对有限组只含`≤`和`≥`的线性不等式，适用于实数，也适用于系数和变量都是有理数的情况。若变量必须是整数，区间非空却未必有整数可选。例如下面两个条件就能说明这一点。

```text
2x ≥ 1
2x ≤ 1
```

上下界都等于0.5，配对后得到`0 ≤ 0`。实数解确实存在，却没有整数解。所以用这种方法处理整数约束，推出矛盾仍能证明无解，没推出矛盾却不能保证有整数解。

## 四、用Python实现消元

手算时，我们先把`y`单独移到不等号一边。程序可以省去除法，直接把两条不等式中`y`的系数抵消。

先把四个条件统一写成`ax + by + c ≤ 0`。固定变量顺序后，用一个元组`(a, b, c)`就能保存一条约束。

| 编号 | 程序中的条件 | 整理后的不等式 | 系数与常数 |
|---|---|---|---|
| A | `x ≥ 0` | `−x ≤ 0` | `(-1, 0, 0)` |
| B | `y ≥ 2x + 1` | `2x − y + 1 ≤ 0` | `(2, -1, 1)` |
| C | `x + y ≤ 7` | `x + y − 7 ≤ 0` | `(1, 1, -7)` |
| D | `2x ≥ 5` | `−2x + 5 ≤ 0` | `(-2, 0, 5)` |

消去`y`时，它在B中的系数是−1，在C中是1，两式相加就得到`3x − 6 ≤ 0`。把这条新约束和内层条件D放在一起，`x`的系数分别是3和−2，直接相加就消不掉了。

办法是把第一条乘2，第二条乘3。两个乘数都是正数，不等号方向不变。相加时，`6x`和`−6x`抵消，常数项留下`−12 + 15 = 3`。于是得到一条不可能成立的不等式`3 ≤ 0`。

下面是消去一列的核心代码。`col`是要消去的变量所在的列，0代表`x`，1代表`y`。正系数对应上界，负系数对应下界，系数为零的行直接保留。为方便下一轮仍用原来的列号，被消去的列保留为零。

```python
def eliminate(rows, col):
    # Each row ends with the constant term; col selects a variable.
    upper = [r for r in rows if r[col] > 0]
    lower = [r for r in rows if r[col] < 0]
    out = [r for r in rows if r[col] == 0]

    # Positive multipliers cancel the selected coefficient.
    for hi in upper:
        for lo in lower:
            a, b = -lo[col], hi[col]
            out.append(tuple(a * p + b * q for p, q in zip(hi, lo, strict=True)))
    return out
```

在内层循环里，`hi`和`lo`分别提供上界和下界。取另一行在该列的系数绝对值作为乘数，便得到了刚才的`a = 2`和`b = 3`。`zip`把两行相同位置上的数配在一起，最后一列的常数也参与运算。缺少上界或下界时，循环不会生成新行，恰好对应上一节的单侧约束。

文末的完整程序先消去外层条件中的`y`，再加入内层条件D，消去`x`。用Python 3.13运行，输出如下。

```text
After y: [(-1, 0, 0), (3, 0, -6)]
After x: [(0, 0, -6), (0, 0, 3)]
Unreachable: True
Certificate: True
```

第二行为什么有两个结果？消去`x`时，`3x − 6 ≤ 0`提供一个上界，A和D各提供一个下界。与A配对得到`−6 ≤ 0`，恒成立。与D配对得到`3 ≤ 0`，恒不成立。所有约束必须同时满足，只要有一条矛盾，就能判定分支不可达。

## 五、用四个数复核无解证明

假设负责检查证明的程序只拿到了最初的四条约束。它有没有必要再运行一遍消元算法？

沿着`3 ≤ 0`往回看，第一步用到了B和C，第二步把它们的和乘2，再加上D的3倍。合起来就是`2B + 2C + 3D`。按A、B、C、D的顺序记下每一条的乘数，得到`(0, 2, 2, 3)`。

![外层条件允许x在0到2之间，内层要求x至少为2.5。用乘数0、2、2、3对四条约束加权，两列变量系数都抵消，常数项为3。](/assets/img/verification-07-not-one-value-tried/fig-07-certificate.png)

*图2　数轴上的区间没有交集，对应于代数推导中的矛盾3 ≤ 0*

检查器只需确认乘数都非负，按这些乘数把原不等式相加，再确认所有变量系数都变成了零，而常数项为正。如果原约束有解，代入这组解后，每条不等式的左端都不大于零。用非负乘数加权求和，结果也只能小于或等于零，不可能等于3。

这四个数就是一份**无解证书**（infeasibility certificate）。程序最后一行的`True`来自证书检查函数，它只读原始约束和乘数，不需要知道消元的次序。

这样的证书并非这个例子碰巧才有。法尔卡斯引理（Farkas' lemma）的一种等价表述是，有限实线性不等式组`Ax ≤ b`无解，当且仅当可以通过非负线性组合推出常数矛盾。第三节中`2x = 1`的整数例子在实数域上有解，自然找不到这样的证书。

## 六、傅里叶的另一项工作

这里的傅里叶，正是研究热传导、提出傅里叶级数的那位数学家。早在19世纪20年代，他就用三维空间中的多面体描述三个变量的线性不等式组。图1里的三角形换成三维的多面体，消去一个变量，留下的就是它在一个坐标平面上的投影。

1826年，傅里叶发表了一篇关于不等式的短文。他原本还计划在一本讨论方程的著作中专门介绍不等式理论，但去世前没能完成这部分。

近一个世纪后，另一条线索来自选举计票。1917年，Lloyd L. Dines研究了这样一个问题。选票已经投完，给第一、第二、第三志愿分别赋予不同的权重，哪些计分方式能让指定候选人胜出？选票已知时，候选人的总分是权重的线性函数，要比较两人的得分，就得到一条关于权重的不等式。Dines用消元法研究了这些不等式能否同时成立。

莫茨金（Theodore Motzkin）在1934年完成的博士论文中系统研究了线性不等式，这篇论文于1936年出版。今天，这种逐个消去变量的方法同时带着两人的名字。

## 七、消元的代价

一个变量有10条下界和10条上界，消去它会生成100条约束。如果这100条约束对下一个变量恰好给出50条上界和50条下界，下一轮就有2500次配对。这还没有考虑乘法使系数变大带来的计算成本。

如果某一列有`p`个正系数、`q`个负系数，另有`r`行的系数为零，代码会生成`p × q`行，原样保留`r`行。下一轮要处理的就是`p × q + r`行。

以A、B、C、D四条约束为例，先消`x`，两条上界与两条下界会生成4行。先消`y`，一对上下界生成1行，另有2行原样保留，合计3行。消元之前数一数每列的正负系数和零，就能比较不同顺序下一步的开销。

如果只关心约束有没有解，逐轮生成整个投影就可能做了许多额外的工作。Z3处理线性实数算术时主要使用对偶单纯形法（dual simplex）。这种方法维护一组候选取值，逐步处理被违反的约束，避免显式生成全部配对。Z3也提供`fm`策略，需要消去变量时可以直接使用。

本篇的程序只用到了整数系数。尽管变量可以取实数，消元只做整数乘法和加法，Python能够精确地算出最后的常数3。如果系数改用浮点数，一条本应化成`0 ≤ 0`的不等式会不会被判成矛盾？下一篇就看一个这样的例子。

## 延伸阅读

- [线性不等式与法尔卡斯引理](https://www.cse.iitb.ac.in/~rgurjar/CS602_2020/LectureNotes/lec6.pdf)，从消元推导无解证书。
- Tinne Hoff Kjeldsen，[线性不等式理论发展的不同动机与目标](https://old.math.nsc.ru/LBRT/g2/english/ssk/kjeldsen_farkas.pdf)，介绍傅里叶、法尔卡斯和莫茨金等人的工作。
- Z3官方指南，[算术求解算法](https://microsoft.github.io/z3guide/docs/theories/Arithmetic/)与[消元策略fm](https://microsoft.github.io/z3guide/docs/strategies/summary/#tactic-fm)。

## 完整程序清单

```python
def eliminate(rows, col):
    # Each row ends with the constant term; col selects a variable.
    upper = [r for r in rows if r[col] > 0]
    lower = [r for r in rows if r[col] < 0]
    out = [r for r in rows if r[col] == 0]

    # Positive multipliers cancel the selected coefficient.
    for hi in upper:
        for lo in lower:
            a, b = -lo[col], hi[col]
            out.append(tuple(a * p + b * q for p, q in zip(hi, lo, strict=True)))
    return out


def is_contradiction(row):
    # A positive constant with no variables means c <= 0 is false.
    return all(a == 0 for a in row[:-1]) and row[-1] > 0


def verify_certificate(rows, weights):
    # Check the proposed proof using only the original inequalities.
    if len(weights) != len(rows) or any(w < 0 for w in weights):
        return False
    total = tuple(sum(w * v for w, v in zip(weights, column, strict=True))
                  for column in zip(*rows, strict=True))
    return is_contradiction(total)


# Columns are x, y, and the constant, in that order.
bounds = [
    (-1,  0,  0),  # x >= 0
    ( 2, -1,  1),  # y >= 2x + 1
    ( 1,  1, -7),  # y <= 7 - x
]
guard = (-2, 0, 5)  # x >= 5/2

# First project onto x, then check whether the branch is reachable.
projected = eliminate(bounds, 1)
print("After y:", projected)
final = eliminate(projected + [guard], 0)
print("After x:", final)
print("Unreachable:", any(is_contradiction(r) for r in final))

# The checker does not need to know the elimination order.
print("Certificate:", verify_certificate(bounds + [guard], (0, 2, 2, 3)))
```
