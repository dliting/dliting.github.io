---
slug: cluster-master-election-algorithm
title: "一种集群Master节点选举算法"
date: 2012-10-12
series: 分布式系统
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/8064073
  date: 2012-10-12
---
现在主流的分布式集群一致性问题大多都吸收了 PAXOS 算法的思想。然而，如果完全按照 Leslie Lamport 的论文，实现复杂度比较高。因此，大多数实现都采用 PAXOS 的某种变形。Lamport 的重要贡献，是把分布式一致性的问题形式化并给出了证明，给出了理论指导。

为简化实现，常见的分布式系统或者是采用 Master-Slaves 结构，或者是采用某种随机算法，防止破坏一致性。例如，传统的以太网 CSMA/CD 的算法实际上就是一种解决分布式一致性的随机算法。一般来说，有 Master 的集群，结构更简单。下面是我整理出来的一种 Master 节点选举算法，除了 PAXOS 外，还借鉴了 OSPF 协议的设计。

## 说明

- 每个服务器都有一个"标识-纪元"对：`(id, epoch)`。
- 其中，id 是启动节点时统一分配的数字标识。Epoch 是集群数据的版本，每次修改集群中的数据，epoch 都递增 1。
- 与每个节点建立连接后，首先会得到对方 `(id, epoch, master_id)`。
- 节点启动时，epoch 设置为 0，master_id 和 candidate_id 都设为无效值。

## 算法描述

与每个节点建立连接后，首先会得到对方 `(id, epoch)`。

**I. 启动选举超时定时器。**

若以前有定时器，则重启。若超过时间 t，则转到 V。

**II. Master 发现。**

若超时时间内发现 Master 可用，则取消定时器，转到 VI。

**III. 更新 Candidate。**

找出所有节点中 `(id, epoch)` 符合 Master 候选条件的节点，标记为候选者 Candidate。若 Candidate 发生变化，则转到 I。

**IV. 候选阶段。**

等待候选计时器超时，如果期间有节点加入或离开，则转到 II。

**V. 标记阶段。**

标记 Candidate 为 Master。

**VI. Master 选举完成。**

其中，引入超时 t，可以避免多个服务器同时启动时导致 Master 选举抖动。第 II 步和第 IV 步可以用于处理节点崩溃的情况。

(https://blog.csdn.net/DLite/article/details/8064073)
