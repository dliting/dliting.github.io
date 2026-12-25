---
slug: httplook-jvm-crash
title: "HTTPLook引起JVM崩溃"
date: 2009-04-07
series: Java编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/4054474
  date: 2009-04-07
---
上周用Java写了一个检查网络中设备状态的程序，结果JVM每隔十几分钟就会莫名其妙地崩溃一次。错误类似下面：

```text
#
# An unexpected error has been detected by Java Runtime Environment:
#
#  EXCEPTION_ACCESS_VIOLATION (0xc0000005) at pc=0x100012c7, pid=4252, tid=2696
#
# Java VM: Java HotSpot(TM) Client VM (1.6.0-rc-b104 mixed mode, sharing)
# Problematic frame:
# C  [hlcap.dll+0x12c7]
#
# If you would like to submit a bug report, please visit:
#   http://java.sun.com/webapps/bugreport/crash.jsp
```

胡乱找了一堆可能的原因，都没有解决。后来静下心仔细想了想，可能从"hlcap.dll"这个动态链接库能找到一些线索。从网上查了一下，果然如此，网上很多人也遇到相关的问题。hlcap.dll 是 HTTPLook 这个工具带的一个 dll，有时会导致系统中其他进程崩溃，卸载不用 HTTPLook 就好了。

(https://blog.csdn.net/DLite/article/details/4054474)
