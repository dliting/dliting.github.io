---
slug: meridian-location-aware-p2p
title: "一种位置感知P2P网络：Meridian"
date: 2009-03-19
series: 分布式系统
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/4003486
  date: 2009-03-19
---
Meridian是由 [Cornell](http://www.cornell.edu/) 大学发起的开源P2P网络系统，用于在大规模分布式系统中进行位置感知的节点和路径选择。它不必使用虚拟座标系，而是提供一种简单的轻量级框架来跟踪节点的位置信息。事实上，它使用了 gossip 协议，通过"查询—响应"来直接测量距离。Meridian的开发团队目前基于 Meridian 实现了3方面应用：

1. 找到离指定目标最近（时延最短）的节点；
2. 找到给定节点集的中心节点；
3. 发现在离某个节点在一定时延边界内的多个目标。

在 Meridian 中，距离的测量通过多跳的查询来实现。此外，Meridian 还提供了一种类C的查询语言 MQL——Meridian Query Language，其他开发人员可以用 MQL 实现不同的距离度量算法。MQL 程序的执行采用与主动网络类似的方法，每个节点作为宿主执行并传递。

Meridian的主页：http://www.cs.cornell.edu/People/egs/Meridian/

(https://blog.csdn.net/DLite/article/details/4003486)
