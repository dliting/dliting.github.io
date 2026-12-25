---
slug: sybase-backup-server-command-line
title: "从命令行启动Sybase Backup Server的问题"
date: 2006-02-24
series: 数据库
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/608482
  date: 2006-02-24
---
(https://blog.csdn.net/DLite/article/details/608482)

在Solaris中，直接用命令行启动Backup Server 11.9.2：

$RUN\_MYDS\_back&

然后注销用户，会发现Backup Server也终止了。必须用：

$nohop RUN\_MYDS\_back&

注销用户才不影响服务的运行。

由此看出，Sybase Backup Server没有严格遵循deamon编程规则，没有忽略挂断信号(SIGHUP)。

Sybase的另一个问题出在Sybase Replication Server 11.5.1中。如果按以下方式启动：

$RUN\_MYRS&

虽然不会出现Backup Server那样的问题，但如果你在终端里按下了Ctrl+C键，服务就会停掉，同时会Dump内存映像。显然，即使在后台运行，RS也会捕获SIGINT信号。所以，通常的处理方式是，启动完RS，马上注销用户，以防误操作。

顺便说一下，Adaptive Server这两个问题都不会出现。看来，在这几个产品中，Sybase还是最重视它在关键应用投入的。
