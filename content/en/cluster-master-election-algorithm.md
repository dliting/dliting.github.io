---
slug: cluster-master-election-algorithm
title: "A Master-Node Election Algorithm for Clusters"
date: 2012-10-12
series: Distributed Systems
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/8064073
  date: 2012-10-12
translated: 2026-12-23
---

Most mainstream distributed-cluster consistency schemes absorb ideas from the PAXOS algorithm. Implementing Leslie Lamport's paper to the letter, however, is fairly complicated, so most real systems adopt some PAXOS variant. Lamport's key contribution was to formalize the distributed-consistency problem and prove it, providing theoretical guidance.

To simplify implementations, common distributed systems either adopt a Master-Slaves structure or use some randomized algorithm to avoid breaking consistency. The classic Ethernet CSMA/CD scheme, for example, is in effect a randomized algorithm for a distributed-consistency problem. In general, a cluster with a Master has a simpler structure. Below is an election algorithm for the Master node that I worked out; besides PAXOS, it also borrows from the design of the OSPF protocol.

## Definitions

- Every server has an "identity–epoch" pair: `(id, epoch)`.
- The id is a numeric identifier assigned uniformly when the node is launched. The epoch is the version of the cluster data; every modification of cluster data increments the epoch by 1.
- On establishing a connection with each node, one first obtains the peer's `(id, epoch, master_id)`.
- When a node starts, its epoch is set to 0, and master_id and candidate_id are both set to an invalid value.

## Algorithm

On establishing a connection with each node, one first obtains the peer's `(id, epoch)`.

**I. Start the election timeout timer.**

If a timer is already running, restart it. If time t elapses, go to V.

**II. Master discovery.**

If a live Master is found within the timeout, cancel the timer and go to VI.

**III. Update the Candidate.**

Among all nodes, mark the node whose `(id, epoch)` satisfies the Master candidacy criteria as the Candidate. If the Candidate changes, go to I.

**IV. Candidacy phase.**

Wait for the candidacy timer to expire; if any node joins or leaves during the wait, go to II.

**V. Marking phase.**

Mark the Candidate as the Master.

**VI. Master election complete.**

The timeout t exists to prevent election thrashing when several servers start simultaneously. Steps II and IV also serve to handle node crashes.
