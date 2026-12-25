---
slug: windows-open-file-limit
title: "Windows打开文件数的限制"
date: 2009-05-20
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/4204447
  date: 2009-05-20
---
在注册表中：

```text
HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Windows\USERProcessHandleQuota
```

XP上缺省是 10000。

另，根据 MSDN 描述，C运行库在 Windows 中打开文件数的限制如下：

> C run-time I/O now supports many more open files on Win32 platforms than in previous versions. Up to 2,048 files can be open simultaneously at the lowio level (that is, opened and accessed by means of the _open, _read, _write, and so forth family of I/O functions). Up to 512 files can be open simultaneously at the stdio level (that is, opened and accessed by means of the fopen, fgetc, fputc, and so forth family of functions). The limit of 512 open files at the stdio level can be increased to a maximum of 2,048 by means of the _setmaxstdio function.

大意是：C运行时I/O在Win32平台上支持同时打开更多文件。在 lowio 层（通过 _open、_read、_write 等函数族打开和访问）最多可同时打开 2048 个文件；在 stdio 层（通过 fopen、fgetc、fputc 等函数族）最多可同时打开 512 个文件。stdio 层 512 个打开文件的上限，可以通过 _setmaxstdio 函数提高到最多 2048。

(https://blog.csdn.net/DLite/article/details/4204447)
