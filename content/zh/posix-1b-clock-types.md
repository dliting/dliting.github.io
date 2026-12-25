---
slug: posix-1b-clock-types
title: "POSIX.1b定义的几种时钟类型"
date: 2010-10-22
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/5959783
  date: 2010-10-22
---
定义在 `include/linux/time.h` 中：

```text
CLOCK_REALTIME
       Systemwide realtime clock.

CLOCK_MONOTONIC
       Represents monotonic time. Cannot be set.

CLOCK_PROCESS_CPUTIME_ID
       High resolution per-process timer.

CLOCK_THREAD_CPUTIME_ID
       Thread-specific timer.

CLOCK_REALTIME_HR
       High resolution version of CLOCK_REALTIME.

CLOCK_MONOTONIC_HR
       High resolution version of CLOCK_MONOTONIC.
```

各时钟含义如下：

- `CLOCK_REALTIME`：系统级实时时钟。
- `CLOCK_MONOTONIC`：单调时间，不可被设置。
- `CLOCK_PROCESS_CPUTIME_ID`：高分辨率的进程级定时器。
- `CLOCK_THREAD_CPUTIME_ID`：线程专用定时器。
- `CLOCK_REALTIME_HR`：`CLOCK_REALTIME` 的高分辨率版本。
- `CLOCK_MONOTONIC_HR`：`CLOCK_MONOTONIC` 的高分辨率版本。

如无特殊注明，这些时钟可以通过 `clock_gettime`、`clock_settime` 获得和设置。

(https://blog.csdn.net/DLite/article/details/5959783)
