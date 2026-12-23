# NLang 系列英译术语表（glossary）

> 系列级统一：所有 nlang 系列译文（发布记、并发语言实现、泛型实现启示、调试器实现）
> 必须按本表用词，保证跨篇一致。审核代理按本表校对。
> 更新纪律：新术语先入表再用；译文与表冲突以表为准，表有错改表并回溯全系列。
> 代码块规则：真实代码逐字节保留，块内中文注释译成英文；
> 图示 text 块（架构图/命名规则示意等）内的散文可译英文，路径/命令/箭头逐字保留。

## 项目与组件名
| 中文 | 英文 |
|---|---|
| NLang | NLang（不译） |
| 编译器（ncc） | the compiler (ncc) |
| 虚拟机（nvm） | the virtual machine (nvm) |
| 字节码反汇编器（ndisasm） | the bytecode disassembler (ndisasm) |
| IDE（nide） | the IDE (nide) |
| 字节码 | bytecode |
| 解释器 | interpreter |
| 运行时 | runtime |
| 前端/后端 | front end / back end |

## 语言特性
| 中文 | 英文 |
|---|---|
| 静态类型 | statically typed / static typing |
| 泛型容器 | generic containers |
| 字符串插值 | string interpolation |
| 函数引用（Func） | function references (Func) |
| 命名空间 | namespace |
| 包扩展机制 | package extension mechanism |
| 可嵌入 | embeddable / embedding |

## 并发系列
| 中文 | 英文 |
|---|---|
| 并发模型 | concurrency model |
| 协程 | coroutine |
| 载体线程 | carrier thread |
| 任务 | task |
| 通道 | channel |
| 原子操作 | atomic operations |
| 锁 | lock |
| 互斥锁 | mutex |
| 自旋锁 | spin lock |
| 读写锁 | reader-writer lock |
| Future/Promise | Future/Promise（不译） |
| 多选（select） | select（多路复用时用小写 select） |
| 定时器 | timer |
| 调度器 | scheduler |
| 抢占式/协作式 | preemptive / cooperative |
| 假并发/真并发 | "pseudo concurrency" / real concurrency |
| 真正的并发 | genuine concurrency |
| 挂起/恢复 | suspend / resume |
| 暂停 | pause（调试器语境）|
| park | park（调度语境，不译） |

## 泛型系列
| 中文 | 英文 |
|---|---|
| 泛型实例化 | generic instantiation |
| 实例化共享 | instantiation sharing |
| 类型擦除 | type erasure |
| 编译期条目 | compile-time artifacts |
| 类型参数约束 | type parameter constraints |
| 运行时安全 | runtime safety |
| 单态化 | monomorphization |

## 调试器系列
| 中文 | 英文 |
|---|---|
| 断点 | breakpoint |
| 命中断点 | hit a breakpoint |
| 单步进入 | step into |
| 单步越过 | step over |
| 单步跳出 | step out |
| 调用栈 | call stack |
| 栈帧 | stack frame |
| 调用栈深度 | call stack depth |
| 变量检查 | variable inspection |
| 符号/符号表 | symbol / symbol table |
| 指令地址 | instruction address |
| 目标进程/被调试进程 | target process / debugee |
| 线程组 | thread group |
| 调度锁 | scheduler lock（gdb scheduler-locking 语境） |

## 发布记通用
| 中文 | 英文 |
|---|---|
| 发布记 | release notes / announced |
| Releases 页 | GitHub Releases |
| 安装包/免安装 | installer / no-install zip |
| 路线图 | roadmap |
