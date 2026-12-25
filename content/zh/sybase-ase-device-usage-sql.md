---
slug: sybase-ase-device-usage-sql
title: "用SQL查看ASE数据库设备的使用情况"
date: 2006-02-27
series: 数据库
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/611508
  date: 2006-02-27
---
Sybase ASE本身不提供直接查看设备使用情况的系统存储过程。我写了一个SQL，可以实现查看各设备的总空间、已用空间和剩余空间，如下：

/* 查看数据库设备的使用情况 */
use master
go
select d.name, total=(d.high - d.low + 1)/512,
used=sum(u.size)/512,
free=(d.high-d.low - sum(u.size) + 1)/512
from sysdevices d, sysusages u
where u.vstart between d.low and d.high
and cntrltype=0
group by d.name
order by d.name
go

(https://blog.csdn.net/DLite/article/details/611508)
