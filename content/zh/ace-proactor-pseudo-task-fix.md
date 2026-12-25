---
slug: ace-proactor-pseudo-task-fix
title: "解决ACE_Proactor中psudo_task不能正常结束的问题"
date: 2012-06-03
series: C/C++编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/7627482
  date: 2012-06-03
---
`ACE_Proactor` 的 psudo_task 是一个单独的后台线程，目的是模拟某些系统不支持的异步操作，比如 Win2000 中的 `Connect()` 调用。

然而，由于 ACE 的程序不完善，在调用 `ACE_Proactor::end_proactor_event_loop()` 后，无法结束 psudo_task 线程。通常的解决办法是删除 proactor 实例。

更多关于这个问题的讨论可以参见：http://tech.groups.yahoo.com/group/ace-users/message/34524

(https://blog.csdn.net/DLite/article/details/7627482)
