---
slug: generics-impl-5-type-parameter-constraints
title: "泛型实现启示（五）：类型参数约束"
date: 2026-12-21
series: 编译技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172810280
  date: 2026-12-21
---
编译器检查普通函数里的`a + b`时，可以根据两个操作数的类型决定怎样相加。换成泛型函数，编译器看到的可能只是一个`T`。它怎么知道这行代码合法？如果整数和浮点数共用一份字节码，虚拟机又怎么知道该执行哪种加法？

以NLang的泛型函数`add`为例。

```nlang
T add<T: number>(T a, T b) {
    return a + b;
}
```

在`add<int>(100, 28)`这次调用中，`T`是类型参数，`number`是它的约束，`int`是调用者给出的类型实参。三者各有用途。同一条约束有两种用途。对函数的作者，它说明函数体里可以使用哪些操作。对调用者，它限定了哪些类型可以传给函数。

IMGP1

## 一、编译器怎样表示约束

解析`add`的声明时，编译器要把两个形参和返回值中的`T`关联到同一个类型参数。NLang按声明顺序给类型参数编号，再按相同的顺序保存各自的约束列表。把`add`的声明简化成一张表，就能看出这些信息怎样关联。

| 声明中的位置 | 编译器记录的信息 |
| --- | --- |
| 类型参数`T` | 序号为0，约束列表中有一项`number` |
| 形参`a`、`b` | 都引用类型参数0 |
| 返回值 | 引用类型参数0 |

`number`和`ordered`是NLang内置的**族约束**。编译器用一个标记表示类型族，检查具体类型时再查该族的成员表。`number`的表里有8种整数类型以及`float`、`double`。因此，声明中只需保存族的标记，所有函数共用一份成员表。

类或接口约束需要保存更多信息。例如`T: Comparable<T>`既要指明接口`Comparable`，还要记住它的类型实参就是当前的`T`。如果只保留接口名，编译器就无法区分`Comparable<Doc>`和`Comparable<int>`。

## 二、函数体与调用点

同一条约束，编译器要从两个方向使用。

**检查函数体时，约束是已知条件。** 编译器沿着`a`和`b`的类型找到类型参数0，得知它受`number`约束。NLang为这种情形规定了运算规则，两个同为`T`的数可以相加，表达式的类型仍是`T`。因此`a + b`合法，结果也符合函数声明的返回类型。

**检查调用时，约束是调用者必须满足的条件。** 对于`add<int>(100, 28)`，编译器要确认`int`属于`number`，还要检查100和28能否传给两个`int`形参。

即使把函数体改成`return a;`，`add<string>(“a”, “b”)`依然编译失败。加法已经删掉了，声明中的`T: number`仍然排除了`string`。

不同模块分开编译时，调用方可能根本看不到函数体。NLang把`T`和它的约束`number`写进模块的函数记录。导入`add`时，编译器据此重建声明，就能检查调用。

Java有类型擦除，编译器怎样从`.class`文件里读回约束？把`static <T extends Number> T first(T a, T b) { return a; }`放进`Pick`类，编译后执行`javap -v Pick`。同一个方法有两份类型信息。JVM调用方法用的描述符（`descriptor`）中，两个参数和返回值都已擦除为`Number`。泛型签名（`Signature`）仍保留着`T extends Number`和三处`T`的对应关系。

因此，即使手里只有`Pick.class`，`javac`也能编译`Integer n = Pick.first(1, 2);`，并在调用指令后插入`checkcast`，把返回值转回`Integer`。

## 三、共享指令如何选择加法

到这里，编译器已经确认`a + b`可以写进函数体。接下来还有一个实现问题。`add<byte>`和`add<int>`需要处理不同宽度的整数，NLang却只为`add`生成一份字节码。

把下面的完整程序保存为`sum.n`，用编译器`ncc build sum.n`编出模块`sum.ncu`，用虚拟机`nvm sum.ncu`执行；再用反汇编器`ndisasm sum.ncu`观察两次泛型调用。

```nlang
import io;

T add<T: number>(T a, T b) {
    return a + b;
}

int main() {
    byte x = 100;
    byte y = 28;
    int direct = x + y;
    int generic = add<byte>(x, y);
    int wide = add<int>(100, 28);
    io.print(direct);
    io.print(generic);
    io.print(wide);
    return 0;
}
```

以下摘录保留了两条调用指令和它们共同执行的加法指令。`base`是实参起始槽，`desc`是调用点描述符索引，`0xFFFF`表示这次调用不带描述符；两次调用这两个字段相同，区别只在`own`。`add_t`是共享函数体里按类型实参分派的加法指令；`add<int>`是具体种类的加法指令，与调用写法`add<int>(...)`同名，反汇编里指指令。

```text
sum.main
0070: call [0] sum.add base=40 desc=0xffff own=0x0
00a8: call [0] sum.add base=40 desc=0xffff own=0x1

sum.add
000c: add_t dst=16 ordinal=128 lhs=16 rhs=64
```

两条`call`都指向函数表中的第0项`sum.add`。区别在`own`字段，它是模块类型描述符表的下标。用NLang的模块装载器（代码里的`ModuleLoader`类）读取`sum.ncu`，可以列出它的类型描述符表`descriptorTable`。下表第二列是该表每条记录的`spelling`字段，也就是描述符的字符串写法。

| 表下标 | `spelling`（类型描述符） | 本次调用中`T`的取值 |
| --- | --- | --- |
| 0 | `sum.add<byte>` | `byte` |
| 1 | `sum.add<int>` | `int` |

调用时，虚拟机把选中的描述符关联到新建的调用帧。进入`sum.add`后，`add_t`还要指定用哪个类型参数。它的`ordinal`值为128，按8位编码写作`1000 0000`。最高位为1，表示读取函数自己的类型参数。其余七位为0，表示取第一个。

泛型类的方法会同时遇到两套类型参数。下面的`Box<E>`上挂了一个自带类型参数的方法：

```nlang
class Box<E: number> {
    public E v;
    public Box(E x) { v = x; }
    public E dbl() { return v + v; }
    public R plus<R: number>(R a, R b) { return a + b; }
}
```

编译后，`dbl`和`plus`里各有一条`add_t`：`dbl`的`ordinal`为0，读的是类的`E`；`plus`的`ordinal`为128，读的是方法自己的`R`。最高位为0，表示去类的类型参数里取；为1，表示去方法自己的类型参数里取。两条指令的低七位都是0，各自取那套参数里的第一个。

回到`sum.add`：**`own`选中本次调用的描述符，`ordinal`再从中选出一个类型实参。** 因而两次执行的`ordinal`完全相同，读出的类型却分别是`byte`和`int`。

虚拟机把读出的类型映射成表下标，从加法运算表`kAddTable`中取出对应的函数并调用。普通加法指令`add<int>`也用这张表，类型直接来自指令。

选择哪种加法，也可以在编译时决定。Rust编译器`rustc`通常采用**单态化**。同一个泛型`add`分别用于`i32`和`f64`时，编译器会为这两种类型生成相应的实例，各自调用具体类型的加法实现。这样省去了NLang的`add_t`在执行时读取类型、查表的步骤，代价是实例越多，生成的代码可能越大。

## 四、放宽约束的代价

把`sum.n`中`T: number`改成`T: ordered`（`ordered`收得比`number`宽），两处调用的类型实参仍然合法，编译器却在`add`函数体里那行`a + b`处报错。

```text
operator "+" is not available for the type parameter "T" under its constraint.
```

即使把`main`简化成`int main() { return 0; }`，没有任何地方调用`add`，错误依旧。原因就在于前面两次检查的方向不同。

IMGP2

从调用者看，`ordered`允许传入更多类型。从函数体看，编译器能据此推断的条件反而更少。比如`enum Color { Red, Green }`中两个枚举值默认为0和1。直接写`Color.Red + Color.Green`，NLang会生成整数加法指令，得到`int`值1。即使这个具体表达式能相加，结果类型也已经变了。它无法证明任意`T: ordered`相加都能得到`T`类型的结果。

NLang直接规定了每种族约束允许哪些运算。Go的泛型还允许程序员写出类型集合。例如`T interface{ ~int | ~string }`允许底层类型为`int`或`string`的类型。集合中每一种类型都支持同型的`+`，所以可以写`return a + b`。传入整数时是加法，传入字符串时是拼接。

### 同型相加，结果也同型吗

设计泛型约束时，能否使用`+`和结果能否作为`T`返回，要分开考虑。

Java的`<T extends Number>`在第一步就遇到了问题。数值加法要求操作数是基本数值类型，或能拆箱为基本数值类型。`Integer`能拆箱成`int`，同样继承`Number`的`BigDecimal`却不能。编译器只知道`T`的上界是`Number`，无法为任意`T`确定合法的拆箱转换，因而拒绝`a + b`。

显式调用`a.intValue() + b.intValue()`又遇到了第二个问题。结果是`int`，无法直接作为`T`返回，带小数的`Double`还会丢失小数部分。若希望保留`T`，可以让调用方传入`BinaryOperator<T>`，由泛型方法调用`op.apply(a, b)`。

Rust把这两个条件写在同一条约束里。

```rust
fn add<T: std::ops::Add<Output = T>>(a: T, b: T) -> T {
    a + b
}
```

`Add`的右操作数类型默认为自身。只写`T: Add`，两个`T`就能相加，但实现者还可以另选结果类型。加上`Output = T`，编译器才能确认返回值符合声明。C#的`IAdditionOperators<TSelf, TOther, TResult>`把三个位置都列了出来，`where T : IAdditionOperators<T, T, T>`表达的也是同一个要求。

## 五、类型参数之间的关系

前面检查`add<int>`，只需在类型族的成员表里查找`int`。如果调用发生在另一个泛型函数里，传给`add`的也可能是一个类型参数。

```nlang
T add<T: number>(T a, T b) { return a + b; }   // 约束回到开头的 number 版
U twice<U: ordered>(U x) { return add<U>(x, x); }
```

此时编译器要证明，凡是能传给`twice`的类型，都能传给`add`。**检查具体类型时看它是否属于一个集合，检查类型参数时看一个集合是否包含于另一个集合。**

NLang把两个内置类型族的包含关系直接写成判断规则。相同的族可以匹配，`number`也能满足`ordered`的要求。这里需要的却是反方向。`U`可以是`string`，而`add<string>`不合法，所以即使`main`从未调用`twice`，编译器也会拒绝`add<U>`。

如果`twice`只负责数值翻倍，把约束收紧为`U: number`就能通过。如果要支持任意有序类型，还得说明两个值该如何合并，例如让调用者传入一个操作。

### 同一约束下的不同类型

再看一个容易混淆的例子。把下面的函数单独加入§三那份`sum.n`（先不计§四对约束的改动），编译器会拒绝`a + b`。

```nlang
K sum<K: number, V: number>(K a, V b) {
    return a + b;
}
```

在NLang 0.13.24中，这里的诊断写的是`values of different type parameters cannot be compared`。措辞容易误导，触发错误的是加法表达式中的两个不同类型参数。

`K`和`V`都受`number`约束，却可能分别是`int`和`double`。即使允许二者按普通数值规则混合运算，结果也未必能作为`K`返回。NLang当前的同型泛型加法要求两边引用同一个类型参数，`add_t`也只编码了一个`ordinal`。

如果函数确实要求两个参数同型，开头的`add<T: number>`已经表达了这个要求。如果需要混合计算，可以在调用前把两个实参转换成选定的共同类型，再调用`add`。

### 接口中的类型参数

约束还可以用来检查方法调用。假设有个文档类`Doc`，要从两份文档中选出排序靠前的一份，比较方式由文档类型自己提供。

```nlang
interface Comparable<U> {
    public bool less(U other);
}

T min<T: Comparable<T>>(T a, T b) {
    if (a.less(b)) { return a; }
    return b;
}
```

这里特意把接口的类型参数写成`U`，函数的写成`T`，方便看清两次替换。检查`a.less(b)`时，编译器根据`Comparable<T>`把`U`替换为函数的`T`，于是`b`正好符合要求。检查`min<Doc>`时，函数的`T`又被替换为`Doc`，约束就成了`Comparable<Doc>`。

NLang根据声明的接口实现关系检查这个约束。即使`Doc`有一个签名相同的`less`方法，也要实现`Comparable<Doc>`才能满足约束。如果一个参数同时声明了`T: A & B`，编译器就逐项检查前面那份约束列表，要求两项都成立。

## 六、约束检查的边界

撤销对`sum.n`的实验性修改，重新执行`ncc build sum.n`和`nvm sum.ncu`。三个结果都存进`int`变量，输出却依次是`128`、`-128`和`128`。

| 赋值语句 | 加法表达式的类型 | 存入变量的值 |
| --- | --- | --- |
| `int direct = x + y;` | `int`，两个`byte`在相加前提升为`int` | 128 |
| `int generic = add<byte>(x, y);` | `byte`，函数体里的`T`为`byte` | −128 |
| `int wide = add<int>(100, 28);` | `int`，函数体里的`T`为`int` | 128 |

NLang的`byte`是8位有符号整数。100与28都能用`byte`表示，和却超出了最大值127。`add<byte>`保留结果的低8位`1000 0000`，按有符号补码解释就是−128。函数返回后再把它扩展为`int`，数值仍是−128。

为什么`byte x = 100;`能编译，`byte z = x + y;`却不行？编译器可以直接检查整数字面量100是否落在`byte`的取值范围内。这条规则只适用于字面量。`x + y`的类型是`int`，要把结果缩窄为`byte`，需显式写成`byte z = (x + y) as byte;`，此时`z`为−128。

要让泛型调用也得到128，只需把初始化语句改成`int generic = add<int>(x, y);`。这次两个形参都是`int`，`x`和`y`在传参时就已转换成`int`，加法也按`int`执行。

下面三行就是§三`sum.n`的`main`里那三条赋值，也是下图展示的内容。`main`中相加的两个`byte`仍是100和28：

```nlang
int direct = x + y;
int generic = add<byte>(x, y);
int wide = add<int>(100, 28);
```

IMGP3

### 字面量越界

如果把一个超出`byte`范围的数直接写进函数体，虚拟机会在加法之前就发现问题。把下面的程序保存为`bump.n`，执行`ncc build bump.n`和`nvm bump.ncu`。

```nlang
import io;

T bump<T: number>(T a) {
    return a + 300;
}

int main() {
    io.print(bump<int>(7));
    io.print(bump<byte>(7));
    return 0;
}
```

第一次调用输出`307`，第二次调用抛出`DomainException`。在这个表达式中，NLang要求把字面量300当作`T`的值参与运算。300可以表示为`int`，却不能表示为`byte`。编译器在共享函数体里保留了这项检查。用`ndisasm bump.ncu`可以看到它发生在加法之前。

```text
bump.bump
0006: const_i32 300
000e: check_literal_domain slot=56 ordinal=128 form=0 name=1
0015: add_t dst=8 ordinal=128 lhs=8 rhs=56
```

后两条指令都用`ordinal=128`引用函数的第一个类型参数。`check_literal_domain`先检查300能否表示为本次调用的`T`，检查失败时`add_t`根本不会执行。指令里的`slot`是字面量所在的槽，`form`是字面量的词法种类（0为int32，1为long，2为ulong，3为float，4为double），`name`是参数名在字符串池里的下标，出错时用来点名。在`add<byte>(x, y)`里，超出`byte`范围的是运算结果。在`bump<byte>`里，超出范围的是参与运算的字面量。

### 约束过宽

还有一种错误可以通过细分约束来避免。在NLang 0.13.24中，如果`a`和`b`的类型都是`T`，只要声明`T: number`，下面这个函数体里的`a & b`就能通过编译。

```nlang
T bitAnd<T: number>(T a, T b) {
    return a & b;
}
```

`float`也属于`number`，所以调用能通过类型检查。到了运行时，虚拟机在按位与运算表中找不到浮点数对应的实现，才抛出异常。

一种改进办法是为整数单独定义一个类型族，只让满足整数约束的类型参数参与按位与。这样，函数若仍声明`T: number`，错误就会出现在`bitAnd`函数体的`a & b`处。改用整数约束后，函数体可以通过检查，传入`float`的调用则会被拒绝。

设计泛型接口时，可以从函数体用到的运算反推约束。求较小值只需要比较，求和还要明确结果类型，按位与则需要整数运算。把这些要求准确地写进声明，即使调用者拿到的只有编译好的模块，编译器也能在错误的调用处指出缺少哪项能力。

## 参考

* Java语言规范与虚拟机规范中的[类型擦除](https://docs.oracle.com/javase/specs/jls/se21/html/jls-4.html#jls-4.6)、[方法描述符](https://docs.oracle.com/javase/specs/jvms/se21/html/jvms-4.html#jvms-4.3.3)和[Signature属性](https://docs.oracle.com/javase/specs/jvms/se21/html/jvms-4.html#jvms-4.7.9)
* Rust编译器开发指南中的[单态化与实例收集](https://rustc-dev-guide.rust-lang.org/backend/monomorph.html)
* Go语言规范中的[类型集合](https://go.dev/ref/spec#General_interfaces)与[运算符](https://go.dev/ref/spec#Operators)
* Java语言规范中的[类型变量](https://docs.oracle.com/javase/specs/jls/se21/html/jls-4.html#jls-4.4)、[拆箱转换](https://docs.oracle.com/javase/specs/jls/se21/html/jls-5.html#jls-5.1.8)和[加法运算符](https://docs.oracle.com/javase/specs/jls/se21/html/jls-15.html#jls-15.18)
* Rust标准库的[Add](https://doc.rust-lang.org/std/ops/trait.Add.html)与.NET泛型数学接口[IAdditionOperators](https://learn.microsoft.com/en-us/dotnet/api/system.numerics.iadditionoperators-3)
* [泛型实现启示（一）：模型的选择](https://blog.csdn.net/DLite/article/details/170242246)
* [泛型实现启示（二）：实例化共享](https://blog.csdn.net/DLite/article/details/170657445)
* [泛型实现启示（三）：运行时安全网](https://blog.csdn.net/DLite/article/details/170770343)
* [泛型实现启示（四）：编译期条目生成](https://blog.csdn.net/DLite/article/details/170780587)

文中示例与诊断信息对应NLang 0.13.24。

仓库地址：[github.com/dliting/nlang](https://github.com/dliting/nlang)

版本下载：[github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
