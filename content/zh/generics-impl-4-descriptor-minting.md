---
slug: generics-impl-4-descriptor-minting
title: "泛型实现启示（四）：编译期条目生成"
date: 2026-11-14
series: 编译技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170780587
  date: 2026-11-14
---
在泛型类`Factory<T>`的同一个方法里，有两行看起来很相似的代码。

```text
Box<int> a = Box(7);
Box<T> b = Box(v);
```

当`T`是`int`、`v`也是7时，两个对象的类型和内容完全相同。可是在NLang的反汇编里，第一条构造指令写着`boxes.Box<int>`，第二条却只有一个编号`composition#2`。

编译器明明知道调用者传入了`int`，为什么还要把第二个对象的类型留到运行时才能确定？

## 一、共享代码中的类型信息

假设程序里还用到了`Factory<string>`。如果编译器分别为`Factory<int>`和`Factory<string>`生成两份方法体，就能在每一份里把`T`替换成具体类型。Rust编译泛型函数时采用的单态化（monomorphization）就是这种做法。

如果两个调用共用一份方法体，第二行的`T`就有了两个可能的取值。只看这行代码，虚拟机无法判断这次该创建`Box<int>`还是`Box<string>`。

一种办法是由调用者把所需的类型信息一并传进来。以Go 1.18的泛型实现为例，编译器为共享代码准备字典。假如函数体里需要用到`[]T`的运行时类型，字典里可以直接存放代入实参后的切片类型信息。这样，函数执行时就能从字典中查到所需的类型。

NLang也让共享代码从调用上下文取得类型实参，但它把构造`Box<T>`所需的信息分在两处。编译器在模块中记录怎样组成这个类型，虚拟机执行构造指令时再从当前调用帧取得`T`的值。这样做的好处是，一条记录可以供不同的调用复用。代价是执行到这里时，虚拟机还要完成一次类型绑定。

## 二、两条构造指令

把开头的代码补全，保存为`boxes.n`。`Box`的`name()`方法返回自身的泛型类型名，便于观察每次构造的结果。

```text
import io;

class Box<T> {
    public T value;
    public Box(T v) { value = v; }
    public string name() { return typeName(Box<T>); }
}

class Factory<T> {
    public void show(T v) {
        Box<int> a = Box(7);
        Box<T> b = Box(v);
        io.print(a.name());
        io.print(b.name());
    }
}

int main() {
    Factory<int> fi = Factory<int>();
    Factory<string> fs = Factory<string>();
    fi.show(7);
    fs.show("abc");
    return 0;
}
```

执行`ncc build boxes.n`编译，再用`nvm boxes.ncu`运行。前两行来自`fi.show(7)`，后两行来自`fs.show("abc")`。输出中的`boxes`是模块名。

```text
boxes.Box<int>
boxes.Box<int>
boxes.Box<int>
boxes.Box<string>
```

第一次调用看不出区别。第二次调用时，`a`仍然是`Box<int>`，只有`b`跟着`Factory`的类型实参变成了`Box<string>`。

执行`ndisasm -func show boxes.ncu`，从同一份`show`方法体中摘出两条分配对象的指令。

```text
0008: new 64 class=0 Box desc=boxes.Box<int>
0035: new 64 class=0 Box desc=composition#2
```

两条指令都写着`class=0 Box`。其中的0能定位到`Box`的类定义，却无法区分`Box<int>`和`Box<string>`。区分两者还需要一份记录具体类型实参的元数据，称为**类型描述符**。

两条指令的`desc`字段实际保存的都是模块描述符表的下标。反汇编器查表后，根据条目的内容选择显示方式。

- **静态条目**记录已经确定的类型。第一条指令引用的条目保存了完整类型名`boxes.Box<int>`，反汇编器直接把它显示出来。
- **组合记录**描述怎样构造类型。第二条指令引用的记录指定了模板`boxes.Box`，还指定第一个类型实参要从当前`Factory`实例的类型信息中取得。`composition#2`中的2就是这条记录在表中的下标。

![同一份show方法体中的两条new指令。第一条直接取得Box<int>的描述符，第二条根据当前调用帧里的T取得Box<int>或Box<string>的描述符。](/assets/img/generics-impl-4-descriptor-minting/generics_minting_binding.png)

这里最容易混淆的是**对象的值和类型实参的来源**。`Box(v)`里的`v`提供要存进对象的值，左边的`Box<T>`给出了构造的目标类型。即使运行时能看到`v`指向哪个对象，也不能靠它猜出`T`。

可以在同一文件里增加两个类，再把下面两条调用语句放到`main`的`return 0;`之前。

```text
// 类定义放在 main 之前
class Animal { }
class Cat : Animal { }

// 以下两行放在 main 中
Factory<Animal> f = Factory<Animal>();
f.show(Cat());
```

最后一行输出是`boxes.Box<boxes.Animal>`。传入的对象是`Cat`的实例，但`Factory`的类型实参是`Animal`。如果虚拟机根据对象的实际类型构造`Box<Cat>`，就改变了源码中`Box<T>`的含义。

## 三、类型参数的绑定时机

回到最初的两行代码。它们都在泛型类的同一个方法里，却只有一条指令需要组合记录。编译器判断的依据是**目标类型里是否还含有必须从调用上下文取得的类型参数**。

嵌套类型也遵守这条规则。例如，在创建`b`之后再写一句`Box<Box<T>> c = Box(b);`。外层和内层的模板都已确定，但只要内层还有一个`T`，整个类型就得等到运行时才能确定。若改为`Box<Box<int>>`，编译器就能直接写出完整的类型名。

恢复最初的程序，只把`a`的声明改成`Box<T> a = Box(v);`，重新编译，再看两条`new`指令。

```text
0006: new 64 class=0 Box desc=composition#1
0033: new 64 class=0 Box desc=composition#1
```

现在两处构造都需要从同一位置读取`T`，再把它代入`Box`。编译器只保留一条组合记录，两条指令都引用它。记录的编号也从原来的2变成了1。这个编号只在当前产物的表里有意义，不能用来判断两次编译得到的类型是否相同。

## 四、跨模块的描述符合并

假设模块A和B都引用了同一个库里定义的`boxes.Box`。它们分别编译，各自从0开始给描述符表编号。链接器合并两张表时，会同时遇到两种情况。

![两个模块的本地描述符表合并为一张表。A和B的0号条目代表不同类型，A的1号条目与B的0号条目则合并为同一个Box<string>条目。](/assets/img/generics-impl-4-descriptor-minting/generics_minting_linking.png)

先看两个0号条目。A的0号表示`Box<int>`，B的0号表示`Box<string>`。如果直接沿用原来的下标，B中本来要创建`Box<string>`的指令就会拿到`Box<int>`的描述符。

再看图中两条绿色的记录。它们的本地下标分别是1和0，记录的却都是`boxes.Box<string>`。链接器只需保留一份，并把B中引用本地0号条目的指令改为引用合并表的1号条目。这一步称为**重定位**。

具体怎样判断两条记录能否合并，取决于它们记录了什么。

| 条目 | 链接器比较的内容 | 原因 |
|---|---|---|
| 静态条目 | 包含模板限定名和全部类型实参的规范类型名 | 不同包可以各自定义同名的`Box` |
| 组合记录 | 记录的完整编码，包括模板和类型参数的来源 | 取第一个类型参数与取第二个类型参数可能得到不同结果 |

例如，`Pair<K, V>`的某个方法里同时构造了`Box<K>`和`Box<V>`。即使碰巧有一次调用让`K`和`V`都是`int`，链接器也不能合并这两条组合记录。换成`Pair<int, string>`，这两处构造就需要不同的描述符。

## 五、运行时能缓存什么

开头的程序还留下一个问题。第一次调用`show`时，静态条目和组合记录最终都得到`Box<int>`。虚拟机会为它们保留两份相同的描述符吗？

NLang在加载模块时建立一张与描述符表下标对应的缓存。对于静态条目，虚拟机按规范类型名查找描述符，找不到才创建，然后把指针填入缓存。这种让相同类型复用同一份描述符的做法称为**驻留**（interning）。

组合记录对应的缓存位置则留空。执行第二条`new`时，虚拟机从当前调用帧读取`T`，组成完整类型名，再到同一个驻留池里查找。第一次调用得到`boxes.Box<int>`，正好复用静态条目已经取得的描述符。两个`Box`对象各自分配，只有描述符共享。

为什么不顺手把这次查到的指针填回`composition#2`对应的缓存位置？因为第二次调用仍会经过这条指令，`T`却已经变成了`string`。如果只按下标2查缓存，第二次就会错误地复用`Box<int>`。

因此，同一条组合记录可以复用，绑定后的结果却取决于调用上下文。如果要为绑定结果增加缓存，缓存键除了标识这条记录，还得包含它实际用到的类型实参。

## 参考

- [Rust程序设计语言 · 泛型代码的单态化](https://doc.rust-lang.org/book/ch10-01-syntax.html#performance-of-code-using-generics)
- [Go 1.18泛型实现 · 字典与代码共享](https://go.googlesource.com/proposal/+/master/design/generics-implementation-dictionaries-go1.18.md)
- [《泛型实现启示（一）：模型的选择》](https://blog.csdn.net/DLite/article/details/170242246)
- [《泛型实现启示（二）：实例化共享》](https://blog.csdn.net/DLite/article/details/170657445)
- [《泛型实现启示（三）：运行时安全网》](https://blog.csdn.net/DLite/article/details/170770343)

文中示例与描述对应NLang 0.13.x。反汇编输出取自NLang 0.13.24，指令偏移和表下标可能随编译版本变化。

仓库地址：[github.com/dliting/nlang](https://github.com/dliting/nlang)

版本下载：[github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
