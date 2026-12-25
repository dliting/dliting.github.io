---
slug: sybase-ase-segment-autogrow
title: "Sybase ASE段不能自动扩展空间的问题"
date: 2006-04-05
series: 数据库
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/651747
  date: 2006-04-05
---
在Sybase ASE12.5中，如果Segment建在多个设备上，而且Segment相关的数据库又经过多次空间扩展，则Segment不能自动扩展到后加的空间。这是Sybase ASE的一个缺陷，需要一些技巧绕开。

比如：

```sql
MyDB on Dev1 = 100
MyDB on Dev2 = 20+200
MyDB on Dev2 = 200
MySeg on Dev1
MySeg On Dev2
```

则sp_helpsegment MySeg

发现各设备上可用的空间未Dev1=100,Dev2＝20

Dev2上的200M将不能被使用。

删掉Dev2上的Segment，然后在重建，即可解决。

```sql
sp_dropsegment MySeg, MyDB, Dev2
sp_entendsegment MySeg, MyDB, Dev2
sp_dropsegment 'default', MyDB, Dev2
sp_dropsegment 'master', MyDB, Dev2
```

(https://blog.csdn.net/DLite/article/details/651747)
