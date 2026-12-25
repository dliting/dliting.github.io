---
slug: lnk2005-from-std-string-inheritance
title: "由std::string继承引起的LNK 2005错误"
date: 2013-12-12
series: C/C++编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/17285269
  date: 2013-12-12
---
最近在用 VS2012 构建项目时，发现在编译 DLL 或 EXE 的链接阶段，会提示 LNK2005 错误：

```text
error LNK2005: "public: __thiscall std::basic_string<char,struct std::char_traits<char>,class std::allocator<char> >::~basic_string<char,struct std::char_traits<char>,class std::allocator<char> >(void)" (??1?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@QAE@XZ) already defined in xyz.obj
```

经过排查，确保没有重复类型定义，并且运行库格式一致（都为 /MTd 或 /MDd），没有时间仔细考虑这个问题，只是通过加一个 /force 选项勉强通过编译。

今天在网上搜索，发现其他人也遇到过类似问题，原因是由于导入的动态链接库中，定义了从 `std::string` 派生的类（参见 [MSDN 论坛讨论](http://social.msdn.microsoft.com/Forums/vstudio/en-US/9ec13f84-0396-4078-be2c-2448dc4eef8b/lnk-2005-error-with-dll-in-msvc-10-class-derived-from-stdstring?forum=vcgeneral)）。

而我们引用的库中，也确实有一个从 `std::basic_string<>` 派生的类。

对于这一问题，微软工程师给出的建议是，将继承改为组合，却没有说明引发链接错误的根本原因。

按照上面的建议，将那个类改为组合 `basic_string` 实现，果然问题消失了。

(https://blog.csdn.net/DLite/article/details/17285269)
