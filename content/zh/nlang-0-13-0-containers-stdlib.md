---
slug: nlang-0-13-0-containers-stdlib
title: "NLang 0.13.0发布：按值比较、容器与标准库完善"
date: 2026-12-08
series: 编译技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172027388
  date: 2026-12-08
---
0.13.0主要包括五处语言和库的完善：结构体与容器改按值比较；`const`把不可变写进类型，异常带上原因；类获得静态成员，只初始化一次；数组收成一个类型，改形状不再搬元素；标准库按职责分包，网络库独立成模块。

前四处属语言语义，最后一处改了标准库的组织方式，会动到现有代码，`import builtins;`不再有效，并发类与流类要显式导入。完整清单在文末的升级须知。

## 一、结构体与容器按值比较

对于`==`运算，结构体以前按引用比较，现在按值比较。

嵌套结构体按字段逐层比较：其中`string`字段比内容，类、数组、接口、`func`这些引用形字段比标识。

目前结构体只支持`==`和`!=`；写`<`、`>`，与别的类型或`null`比较，都是编译错误。



```
import io;

struct Point {
    public int x;
    public int y;
}

int main() {
    Point a = Point{x: 1, y: 2};
    Point b = Point{x: 1, y: 2};
    int eq = 0;
    if (a == b) { eq = 1; }
    io.print("point eq: ${eq}");   // 1
    return 0;
}
```

容器沿用同一套规则：`Dict`用结构体作键时按值判等，两份内容相同的记录落在同一格。

结构体作泛型实参时，每道存储边界都深拷贝，`Box<Point>`与外层变量互不影响。

函数值放进容器时同样按身份判等：目标、接收者、形参三项相同，才算同一个函数。

泛型体内对裸类型参数用运算符，以前能编译通过，`==`编出来的是原始槽位比较，对`string`和结构体实例化是静默的错误。现在一律编译报错，并指明是哪个运算符；目前要比较得先转成具体类型，写成`item as string == "a"`。`T`值的存取与传递不受影响。

相等语义换掉之后，旧的编译模块全部要重编，新的加载器拒绝旧的产物格式。新格式里有一处不拷贝：泛型类体内`item = other.item`这类`T`到`T`的字段移动，直接挪记录本身。

结构体赋给类字段、或用花括号初始化器填充时，以前写入的是源记录的同一份数据，现在都深拷贝。

## 二、const类型与异常链

`const class`与`const struct`把不可变写进类型，改动由编译器拦；以前只能靠注释约定。

const类型的实例字段只能在它自己的构造器和字段初始化器里写，别处写是编译错误。

const还约束继承。const基类不能有可变子类，const子类也不能继承可变基类，只有根`Object`豁免。

字段类型另有一层限制：目前数组、非const的类和接口字段还不能声明在const聚合里，容器元素类型必须不可变。

读const聚合里的`List`、`Dict`字段得到的是浅拷贝，改副本不影响原容器。

内置的异常家族改写成const class。`e.message = "x"`这类写入不再编译；用户异常写成`const class MyError : Exception`，附加数据在构造器里安放，经`super(msg)`或`super(msg, cause)`转发。

异常的构造器带上可选的`cause`，签名统一为`Exception(string message, Exception cause = null)`，内置子类同此签名。`cause`只读，没有事后的setter，链不会成环。

运行时输出改为链式。未捕获的异常顶行是`Runtime error: <Type>: <message>`，往下逐层一行`Caused by: <Type>: <message>`；spawn出去又没观察过的失败，在进程收尾时报出同一条链。



```
import io;

const class Config {
    public string env;
    public Config(string e) { this.env = e; }
}

int main() {
    Config c = Config("prod");
    io.print("env: ${c.env}");
    try {
        throw Exception("db missing key 'x'");
    } catch (Exception e) {
        throw Exception("startup failed", e);
    }
    return 0;
}
```

输出里回溯只留文件名：



```
env: prod
Runtime error: Exception: startup failed
Caused by: Exception: db missing key 'x'
Backtrace:
  at main (demo.n:14)
```

## 三、类静态成员与懒初始化

`static`字段给类型一份存储，所有方法、实例与引用它的模块共享；以前这类计数只能借全局对象存放。



```
import io;

class Counter {
    public static int created = 0;
    public static const int LIMIT = 10;
    public Counter() { Counter.created = Counter.created + 1; }
}

int main() {
    Counter a = Counter();
    a = Counter();
    io.print("created: ${Counter.created}");   // 2
    io.print("limit: ${Counter.LIMIT}");       // 10
    return 0;
}
```

三种静态量各有归宿：字段的存储属于类型，不属于实例；`LIMIT`在编译期折叠，不占存储；`static`局部变量保留块作用域，存储只有一份。

静态字段的初始化有三条规则。首次用到任一静态成员时才执行，且只执行一次；并发首用时由一个上下文执行，其余等待；初始化抛出异常时，异常传到首次使用处并复位，下一次使用重试。

另有三处边界。在自身等待的初始化里读带初始化的静态字段，抛`InitializationException`，位置记在读取处；不能折叠的`static const`也走同一条延迟初始化路径，初始化之后只读，接口常量可以取任意声明类型，跨模块同样合法；顶层和泛型上下文里的静态局部变量目前仍是编译错误。

静态槽按限定名跨包链接，懒初始化的规则穿过导入也不变。因此导入图必须无环，出现环就报错，诊断列出环上的每个包。静态槽在模块存续期内是GC根，`ndb`的`i statics`视图列出每个槽与它的初始化阶段。

并发首用时，懒初始化出过一个缺陷：登记等待者的数组没有守卫，扩容会让唤醒方持有已作废的缓冲，初始化器可能执行两遍，也可能损坏堆。现在登记与挂起状态的写入并进同一个临界区。

## 四、统一的数组类型与视图

数组的类型声明，例如`int[]`、`int[,]`、`Array<float>`，以前各是一种类型，现在这些是同一类型，而方括号只是维数标注。

标注目前只在值跨过边界时核对，也就是赋值、传参、返回这三处；不符就抛可捕获的`InvalidCastException`，诊断里给出两个维数。

`as int[,]`按标注取值，`rank()`读出动态维数，`Array(dims)`在运行期按维数构造。

reshape与transpose返回视图，写视图就是写源；只有元素不在行主序上时，reshape目前需要先物化一份稠密拷贝。

切片下标（`m[1:3, :]`）返回视图，负端点从尾部数（`a[:-1]`），负步长反转（`a[::-1]`），切片与标量下标混写时结果里去掉标量那一轴。

逐元素运算按右对齐广播，`tensor.broadcastTo(a, dims)`给出零步长视图；写它会抛可捕获的错误，提示改用reshape得到稠密拷贝。



```
import io;
import tensor;

int main() {
    int[,] m = [[1, 2, 3], [4, 5, 6]];
    int[,] t = tensor.transpose(m);
    t[0, 1] = 40;
    io.print("m[1,0]: ${m[1, 0]}");   // 40
    return 0;
}
```

数组本身是普通`Object`：放进`Object`变量或字段都不装箱，`toString`与相等直接在数组上分派，要用`as int[]`取回原类型。

序列化也带上了数组与视图：视图按稠密拷贝落盘，读回用`io.readArray()`。

整文件二进制读取新增`fs.readBytes`与`fs.readFloats`，后者解的是`FileStream.writeFloat`写出的小端编码，单个文件16 MiB封顶。

目前补齐的运算有`full`、`exp`、`log`、`max`/`min`、`concat`与`sum`，参数与返回值都走这套统一类型。

MNIST多层感知机是这套能力的验收程序：784-64-10的网络在2000/1000条记录的子集上训练，留出精度门限0.85，首次实测0.897；文件顺序固定，初始化带播种，重跑结果一致。

另修掉三类缺陷：`Object`槽里的数组被GC扫走，按静态类型写`Object`型字段会让虚拟机崩溃，经数组字段回指的环进不了序列化。

## 五、网络库独立成模块

`net`是独立的native模块，首次使用时才定位并加载，虚拟机本身不带网络代码。



| 入口                        | 能力     | 要点                                                                      |
| ------------------------- | ------ | ----------------------------------------------------------------------- |
| `TcpListener`/`TcpStream` | 连接与字节流 | 每次调用带超时，`writeAll`有界，`shutdownWrite`半关，`setNoDelay`、`setKeepAlive`与缓冲选项 |
| `UdpSocket`               | 数据报    | connect/send/recv；广播与组播；缓冲可调                                            |
| `net.ping`/`IcmpSocket`   | 可达性    | 重传echo请求到截止期；可达性与往返时间                                                 |

阻塞接口挂起的是虚拟线程，不是操作系统线程，所以成千上万个连接可以同时等，哪怕只有一条操作系统线程可用。

主机名解析交给解析线程池：解析期间调用方挂起，解析出的地址逐个尝试，连不上就换下一个。

这套挂起的底层是`io.parkForIo(fd, events, deadlineMs)`，等到描述符就绪或截止期到达。任何持有文件描述符的native库都能用它，网络库是第一个使用者，模型的来历见[《并发语言实现（一）：并发模型的选择》](https://blog.csdn.net/DLite/article/details/169451720)。

同一个套接字的同一个方向上，目前同时只允许一个操作；再发起并发的读或写会直接抛`SocketException`，不会有两个操作去抢同一串字节。失败抛`SocketException`或`TimeoutException`，两者都是`IOException`的子类。

`SocketException.errorCode`带操作系统错误号，Windows上就是Winsock号，连接被拒是10061，没有系统错误时为0。消息文本跟系统语言走，各平台文案都以`(error N)`这个稳定锚点收尾，程序按编号分支，不从文本猜含义。

平台差异里改了两处：`bind`的接受队列深度成了参数，默认512；超长的UDP数据报按声明长度截断，不抛异常。

写入路径还修掉一个缺陷：每流写入的进度在写入到期后没有复位，紧接的下一次写会静默跳过开头一段字节。

随包发布的示例有echo服务端与客户端、UDP echo、ping、最小HTTP/1.0服务器和1000连接并发基准。下面把服务端与客户端放在同一个进程里跑：



```
import io;
import thread;
import net;

class Echo {
    public TcpStream conn;
    public void run() {
        conn.write("echo:" + conn.readLine(5000) + "\n");
        conn.close();
    }
}

int main() {
    TcpListener srv = TcpListener.bind("127.0.0.1", 0);
    TcpStream cli = TcpStream.connect("127.0.0.1", srv.localPort(), 5000);
    Echo e = Echo();
    e.conn = srv.accept(5000);
    Thread t = thread.spawn(e.run);
    cli.write("morning\n");
    io.print("server says: " + cli.readLine(5000));
    thread.join(t);
    srv.close();
    return 0;
}
```



```
server says: echo:morning
```

## 六、标准库按职责分包

标准库的类按职责分进各自的包，每次构建自动导入的只剩`lang`与`containers`。

同步原语归`concurrent`：`Mutex`、`ReentrantMutex`、`Semaphore`、`AtomicInt`、`Channel<T>`与`WaitGroup`。

线程与异步结果归`thread`：`Thread`、`Future<T>`、`Promise<T>`与`thread.*`函数。

内置包`builtins.n`拆成两个预置包：`lang`带异常家族、层次根`Object`与`String`/`Array`的声明面，`containers`带`List<T>`与`Dict<K,V>`。

`import builtins;`成了未知包，删掉这一行即可。项目自己写的`lang.n`或`containers.n`可以顶替同名的预置包。

流类归入`io`包，`ByteStream`与`FileStream`要写`import io;`才用得到。

`String`与`Array`的方法面改成预置包里的源码声明类，调用时按声明检查实参类型：`string.equals`只接受`string`或`null`，匹配`string`形参的`null`实参按空串读取。

`String`与`Array`在预置包里只作声明持有：`String`目前不能当类型用，`Array`要带类型实参写成`Array<float>`。

显式`import p;`引入的名字，可以裸用，也可以限定使用；通配导入只允许限定使用。

裸调包级自由函数时，编译器会给出一条注明限定拼写的提示。库包根名保留，`using concurrent = int;`是编译错误；根级的用户类与已导入包的类同名不再静默遮蔽，报重定义错误。

## 七、解析器、容器与文档

泛型类型实参里的粘连闭合符（`Box<Box<int>>`）现在在局部声明、形参、字段各处的类型位置都能拆开。语句级的语法错误恢复会清空类型实参嵌套深度，一行写坏不再影响同文件后面的`>>`。

`List<T>`与`Dict<K,V>`新增`copy()`：浅拷贝，容器是新的，元素仍指向原来的对象。

两套参考手册并为一套，`language-spec/`退役，内容搬进`specification/`，条款可按 § 引用；用户泛型补全了条文。

六处规范与实现不一致的地方按实现改写，涉及并发执行模型、`Dict.keys()`的顺序、异常回溯格式与`bool`转换。编译器与虚拟机的调试构建里，断言失败会先打印栈转储再中止。

## 升级须知



1. 旧产物全部重编。加载器拒绝旧格式，`.ncu`与`.npkg`都要用新版编译器重新生成。

2. `import builtins;`删掉。预置包已拆成`lang`与`containers`，这一行现在是未知包。

3. 并发类与流类要显式导入。`Mutex`、`Channel<T>`在`concurrent`，`Thread`、`Future<T>`在`thread`，`ByteStream`与`FileStream`在`io`。

4. `reshape1`到`reshape8`退役，改用`reshape`，维度不确定的那一轴写`-1`。

5. 泛型体内对裸类型参数的`==`不再编译，先`as`成具体类型再比；函数声明上的`const`直接报错。

6. 异常对象不可改。`e.message = ...`这类写入不再编译，要附加数据就自己写`const class`，在构造器里安放。

7. `String`不能当类型用，`Array`要带类型实参。

8. 结构体赋给类字段、用花括号初始化器填充，现在都深拷贝。

## 仓库和下载

* 仓库：[github.com/dliting/nlang](https://github.com/dliting/nlang)

* 下载：[github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

以上描述对应NLang 0.13.0，文中示例均用发布版二进制跑过，后续版本可能调整；更早的版本见releases页面。
