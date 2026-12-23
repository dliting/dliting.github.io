---
slug: lnk2005-from-std-string-inheritance
title: "An LNK2005 Error Caused by Inheriting from std::string"
date: 2013-12-12
series: C/C++ Programming
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/17285269
  date: 2013-12-12
translated: 2026-12-23
---

Recently, while building a project with VS2012, I found that the link stage when building a DLL or EXE reported an LNK2005 error:

```text
error LNK2005: "public: __thiscall std::basic_string<char,struct std::char_traits<char>,class std::allocator<char> >::~basic_string<char,struct std::char_traits<char>,class std::allocator<char> >(void)" (??1?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@QAE@XZ) already defined in xyz.obj
```

After investigation I confirmed there were no duplicate type definitions and that the runtime-library settings were consistent (all /MTd or all /MDd). With no time to dig into the root cause, I merely scraped through the build by adding the /force option.

Today I searched online and found others had hit similar problems: the cause was that an imported DLL defined classes derived from `std::string` (see the [MSDN forum discussion](http://social.msdn.microsoft.com/Forums/vstudio/en-US/9ec13f84-0396-4078-be2c-2448dc4eef8b/lnk-2005-error-with-dll-in-msvc-10-class-derived-from-stdstring?forum=vcgeneral)).

And sure enough, one of the libraries we were using had a class derived from `std::basic_string<>`.

The Microsoft engineer's advice for this problem was to replace inheritance with composition — without explaining the underlying cause of the link error.

Following that advice, I reimplemented the class by composing `basic_string` instead, and the problem indeed went away.
