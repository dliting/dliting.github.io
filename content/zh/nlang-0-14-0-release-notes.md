---
slug: nlang-0-14-0-release-notes
title: "NLang 0.14.0发布：泛型、异常与调试完善"
date: 2026-12-25
series: 编译技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172951560
  date: 2026-12-25
---
NLang 0.13.1~0.14.0主要更新包括：泛型补齐类型参数约束、方法级类型参数与泛型结构体；函数值能捕获变量；异常有了`defer`与`catch`匹配纪律；调试定位搬到带外的行号表；诊断开始为漏写的成员点名候选。库面带来最坏情况线性的正则引擎、`.npkg`包档案、标准库点分子模块与张量SIMD内核层。

本文按每条变化背后的机制讲，对现有代码的影响集中在文末的升级须知。

## 一、泛型：擦除与生成之间的中间路线

泛型有两路成熟做法：Java式类型擦除让一份代码体服务所有实例化，代码省，但运行时不知道具体类型，值类型无法特化；C++模板为每个实例化生成代码，布局精确，代价是代码膨胀。NLang取中间：函数体编译一次共享，布局与分派在实例化点合成（见[《泛型实现启示（一）》](https://blog.csdn.net/DLite/article/details/170242246)）。

0.14.0补齐缺的三块：类型参数约束（0.13.19）、方法级类型参数（0.13.20）、泛型结构体（0.13.21）；实例化信息、`as`区分实例化、接口吃类型参数、跨模块泛型已在同一波段就位。

**类型参数约束。** 类型参数可以在名字后声明准入集合，写法是一个家族关键字（`number`、`ordered`，两者因此成为保留字）或一个类、接口的名字。约束在实例化点核对实参，并在函数体内放开对应的运算符和成员。没有约束时，对裸`T`写`a + b`只能编译报错，要比较得先`as`成具体类型；有了约束，编译器替你记住`T`该是什么。报错落在写出实参的位置，并说明约束声明在哪，与C++20 concepts、Rust的trait bound一致。

```
class Sum<T: number> {
    public T a;
    public T b;
    public Sum(T x, T y) { a = x; b = y; }
    public T add() { return a + b; }
}

Sum<string> s = Sum<string>("a", "b");
```

```
sum.n(line 8, char 1): Error: the type argument "string" does not satisfy the constraint "number" of the type parameter "T" of "Sum" (the constraint is declared at sum.n:1).
```

约束可以用`&`写成合取，不满足的逐条报告；`ordered`家族含枚举，按底层整数比较；`number`家族含位运算，浮点实例化不带位运算，走可捕获的错误通道。

**方法级类型参数。** 成员方法与自由函数都能在名字后声明自己的类型参数，与所属类独立。编译期拦不住的越界由运行期守卫兜底：字面量参与`T`的运算前，虚拟机先检查它能否表示为本次实例化的种类，不能就抛`DomainException`，加法不会执行。

**泛型结构体。** 值类型也可以进泛型了：

```
struct Pair<K: ordered, V> {
    public K first;
    public V second;
    public Pair(K a, V b) { first = a; second = b; }
}

Pair<string, int> p = Pair<string, int>("answer", 42);
// p.first < "b" 成立：K: ordered 让字符串键能用 <
```

泛型结构体没有自己的运行时形状：每个实例化点按实参合成一行具体布局，去重靠规范拼写，同一实例化从任何模块看都是同一行。构造器体只编译一次，字段访问经布局表解析单元偏移。0.13.21把布局改成单元粒度：8字节的种类占两个单元，其余占一个。字段只能装实参闭合的实例化，`Pair<T, int>`里`T`还开着就在声明处被拒绝。完整机制见[《泛型实现启示（五）》](https://blog.csdn.net/DLite/article/details/172810280)。

## 二、函数值：lambda与共享捕获

`(x) -> x + base`是NLang写lambda的方式（0.13.10），类型是`func<返回值, 参数...>`。捕获的外层变量被搬到堆存储：外层、闭包、捕获同一变量的其他闭包看到的是同一个变量。这是共享捕获，不是复制捕获，行为接近JavaScript，与C++的`[=]`相反。

```
int base = 10;
func<int, int> add = (x) -> x + base;
int r1 = add(5);            // 15
base = 20;
int r2 = add(5);            // 25，闭包看到新值
```

同一主题下还做了一次减法：`out`形参退役（0.13.9），改用`&`引用形参，局部、形参、返回与`foreach`位置都能写。

## 三、异常纪律：defer、catch备选与首次抛出快照

资源清理有三条路：Java的try/finally、C++的RAII、Go的defer，NLang选第三条（0.13.23）：`defer call();`把登记放在资源获取旁边，实参在执行时定格，块退出时按逆序执行，正常完成、`return`、`break`/`continue`、异常穿出都要跑完。`catch`支持类型备选与`when`过滤：命中所列任一类型即算这个子句，形参绑定到最小公共祖先；`when`在类型命中之后、展开之前判断。

```
defer io.print("third");
defer io.print("second");
defer io.print("first");
try {
    throw ParseError("12x");
} catch (DomainException | ParseError e) when (false) {
    code = 1;
} catch (Exception e) {
    code = 2;
}
```

输出`code: 2`，随后`first`、`second`、`third`：第一个`catch`类型命中却被`when (false)`否决，延迟调用按逆序执行。

异常对象在首次抛出时取调用栈快照，此后重抛不覆盖：异常在几层之外被报告时，说的是它从哪抛出，而不是在哪被接住；跨上下文await的失败报任务自己的栈。这与JVM在构造时填充栈轨迹的时机一致。

**拆箱失败变成可捕获。** `o as string`撞上类型不符，以前是宿主层直接死亡，现在抛`InvalidCastException`：

```
Runtime error: InvalidCastException: NLang VM: invalid unbox - expected string, got int
Backtrace:
  at unbox.main (unbox.n:3)
```

**专用退出码101。** 未捕获异常与运行期错误一律以101退出，`main`的`return 1;`仍是1，脚本能区分“自己返回非零”与“崩了”。

`defer`的exactly-once曾被打破（0.13.22修复）：`return`穿越多层`defer`区时，若中途有延迟调用抛出，陈旧块标记留在栈上，异常处理器只排单层，外层清理被静默跳过。故障形态是“少执行”，比“多执行”更难测。

## 四、调试定位：行号表取代锚点指令

调试器要回答“这条字节码在源码哪一行”，机制有两类：把位置信息放进指令流，每条语句前插一条记录指令，每次执行都付解码的税；或者放带外，用一张偏移对行号的表，JVM的LineNumberTable与DWARF的`.debug_line`都是。NLang以前是第一类（`OP_DebugInfo`锚点），0.13.22起改成第二类。

每个函数在字节码之后带一张按偏移排序的（偏移，行号）表，断点绑定、单步、回溯与`ndisasm`里的`; line N`标注都经它解析。

```
function loop.main (frameSize=104, params=0, returnType=i32, file=loop.n)
  bytecode:
    000e: const_i32 1 ; line 5
    001c: var_local 96 ; line 5
    0036: var_local 88 ; line 6
    004e: var_local 96 ; line 5
    0068: jump ->001c
```

`; line N`是表的呈现，不是指令。源文件第5行是循环头，初始化、条件检查、递增各是一个起点，三个位置同属第5行，`jump ->001c`回跳也在这一行名下。给第5行设断点，三个位置都会停。

检查点从“撞见锚点指令”改成派发循环里的到达检查：调试构建里每个落地偏移都要过一遍表，循环回边与空的循环体因此与普通语句同级；这个变体只在调试前端在场时进入，普通运行零代价。行号字段从16位扩到32位，超过65,535行的文件不再报错行。`--no-debug-info`编出的指令不变，只是表为空，回溯显示`?`。

断点解析见[《调试器实现（二）：断点的解析与绑定》](https://blog.csdn.net/DLite/article/details/172712334)。

## 五、诊断：给漏写的成员点名候选

名字解析不上时，除了说“没有”，还要说“它在哪”，Clang与rustc把这个传统叫“did you mean”。两个模块各有一个`Holder`，`deepTotal`只在子模块`tm.deep`那份上，程序却用根模块限定取成员：

```
import tm;

int main() {
    int ok = tm.Holder.total;
    return tm.Holder.deepTotal;
}
```

```
member.n(line 5, char 22): Error: Cannot resolve the field: deepTotal.
member.n(line 5, char 12): Error: (note: "deepTotal" is a member of type 'Holder' in module 'tm.deep'; write 'tm.deep.Holder.deepTotal' and add 'import tm.deep;' (or 'import tm.*');)
```

注记一步给全：正确拼写，加上要补的导入。只有能被限定拼写真实到达的成员才出候选，即类的静态字段与静态方法、枚举常量、接口的常量与静态方法；可见性不符的类型、实例成员、构造函数不出候选。候选来源有两条：源码在手就扫源码，只有产物时按声明面枚举，不含源码的`.npkg`包同样能被点名。

## 六、正则：最坏情况线性的引擎

PCRE风格的引擎逐条试探匹配路径，构造过的输入能让平常的模式退化成指数时间，ReDoS由此而来。Google的RE2改成直接模拟自动机，最坏情况与输入长度成线性，代价是拒绝后向引用与零宽断言。Go的regexp同属这一家族，NLang的`regex`包（0.13.7）也走这条线，支持命名组、惰性重复、锚点与替换模板。

被拒的构造不会静默读成普通文本，而是在模式编译那一刻抛异常，点名原因与字节偏移：

```
Regex re = Regex("(a)\\1");
```

```
Runtime error: RegexException: regex: back references are not supported at byte 4 of pattern
```

正则解析器本身就是NLang写的，回溯的中间帧里能看见标准库源码`regex/parser.n`。嵌套深度、程序尺寸、重复计数三道守卫防止恶意模式耗尽内存。同一版本还加入了位运算`& ^ | ~`与复合赋值。

## 七、库、分发与工具

**`.npkg`包档案（0.13.12）。** 第三方库以单个档案分发：编译器经成员表解析导入，运行期把档案内的单元镜像链接加载，带native DLL的随档案解包到用户包缓存。标准库自身分13个领域包。

**点分子模块（0.13.18）。** 七个超大源文件拆成点分多模块包，如`tensor.kernel`、`http.wire`；语言侧配套包级`protected`，包内兄弟模块互达，包外够不着。部分名字换了拼写，见升级须知。

**纯源码的http栈（0.13.5）。** HTTP/1.1在`net`包之上用NLang源码写成，没有一行自己的native代码；`web`服务框架建于其上。

**张量SIMD内核（0.13.7）。** 数组运算符与按CPU等级分派的SIMD内核立在`tensor`包后，MNIST多层感知机示例改写到运算符面上，训练循环里没有一个逐元素循环：端到端从9.60秒缩到1.71秒，同一负载numpy是0.96秒。

**NIDE导航（0.14.0）。** F12跳到声明，Shift+F12列出引用，F2重命名，前提是当前文件能独立通过解析与语义检查。

0.14.0还审核了并入的dev线代码（0.13.18到0.13.24）。

## 升级须知

1. 全部产物重编：0.14.0的产物格式是NCU 2.36，2.35及更早的镜像会被加载器拒绝。
2. `out`形参退役，改用`&`引用形参，局部、形参、返回、`foreach`位置都能写。
3. 部分标准库名换拼写：`tensor.add`改为`tensor.kernel.add`，`http.HttpParser`改为`http.wire.HttpParser`，HTTP客户端进了`http.client`。
4. 未捕获异常以101退出，按状态1写过的测试要改，`main`的返回值仍原样透传。
5. 拆箱失败现在抛可捕获的`InvalidCastException`，依赖旧崩溃行为的代码要复核；`null`的类下转仍是宿主级失败。
6. 结构体布局变化：8字节字段占两个单元，按固定布局落盘或跨进程交换的结构体两端都要重编。
7. 含后向引用或零宽断言的模式在构造时抛`RegexException`；整段转义文本用`regex.error.quoteMeta`，需`import regex.error;`。
8. `number`、`ordered`、`typeName`是保留字，不能用作标识符。

## 仓库和下载

* 仓库：[github.com/dliting/nlang](https://github.com/dliting/nlang)

* 下载：[github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

以上对应NLang 0.14.0；更早的版本见releases页面。
