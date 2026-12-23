---
slug: distributed-fault-tolerance-1
title: "Fault Tolerance in Distributed Systems (Part 1): An Introduction"
date: 2007-11-25
series: Distributed Systems
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/3026719
  date: 2007-11-25
translated: 2026-12-23
---

This series of posts is drawn from my notes on studying fault tolerance in distributed systems. Comments and discussion on these topics are welcome.

You can reach me at DLite@163.com.

---

One important goal in distributed system design is to build the system in such a way that it can automatically recover from partial failures without seriously affecting overall performance. In particular, when a failure occurs, a distributed system should continue to operate in an acceptable manner while it recovers. In other words, it should tolerate faults and be able, up to a point, to keep operating when errors occur.

## 1. Some Requirements for System Fault Tolerance

### (1) Availability

Availability says something about whether the system can work correctly at a given moment.

### (2) Reliability

Reliability means the system can run continuously without failure. In contrast to availability, reliability is defined in terms of a time interval rather than any given instant. If a system crashes for 1 ms every hour, its availability is still better than 99.9999%, yet the system is highly unreliable. Conversely, a system that never crashes but is taken down for two weeks every August is highly reliable, yet only 98% available. The two properties are clearly not the same.

### (3) Safety

Safety means the system operates correctly even in the face of an accidental failure, without causing any disasters.

### (4) Maintainability

Maintainability measures how easily a failed system can be brought back into service.

## 2. A Classification of Failures

Failures are generally divided into transient, intermittent, and permanent ones.

The typical failures in a distributed system are shown in the table below:

| Failure type | Description |
|---|---|
| Crash failure | The server halts, but it was working correctly up to the moment it stopped |
| Omission failure | Receive failure: the server cannot respond to an incoming request |
|  | Send failure: the server cannot receive incoming messages |
| Timing failure | The server cannot send messages; the server's response arrives outside the specified interval |
| Response failure | Value failure: the server's response is incorrect — the value in the response is wrong |
|  | State-transition failure: the server deviates from the correct flow of control |
| Arbitrary failure | The server may produce arbitrary responses at arbitrary times |

Of these, arbitrary failures are the most severe; they are also known as Byzantine failures. When a Byzantine failure occurs, the server may produce output it has never produced before, yet the error cannot be detected. Worse still, a failed server may even collude with other servers to produce deliberately wrong results. The notorious Windows "blue screen" was designed to avoid exactly this kind of situation as far as possible. This is also why safety is considered an important requirement whenever people talk about dependable systems.

The term "Byzantine" refers to the Byzantine Empire, which existed from 320 to 1453 in the Balkans and in what is now Turkey, and where endless plotting and lying went on among the ruling class. The Byzantine-failure problem was first analyzed by Pease et al. (1980) and Lamport et al. (1982).

Arbitrary failures are closely related to crash failures. A typical example of a crash failure is an operating-system crash, for which there is only one remedy: reboot. Contrary to what one might expect, PCs suffer crash failures so often that designers eventually moved the reset button from the back of the case to the front.

## 3. Masking Failures with Redundancy

If the system is fault tolerant, the best it can do is to hide the occurrence of the failure from other processes. The key technique is to mask failures with redundancy. Three possibilities exist: information redundancy, time redundancy, and physical redundancy.

With information redundancy, extra bits are added so that garbled bits can be restored. For example, Hamming codes can be added to transmitted data so that noise picked up on the transmission line can be recovered from.

With time redundancy, an action is performed, and then, if need be, performed again. Transactions are an example of this approach: if a transaction aborts, it can harmlessly be executed again. Time redundancy is especially useful when errors are transient or intermittent. The retransmission mechanism of TCP/IP is another example.

With physical redundancy, extra equipment or processes are added, making it possible for the system as a whole to tolerate the failure or malfunction of some of its components. Physical redundancy can be applied in hardware or in software. One well-known design is TMR (Triple Modular Redundancy). In a TMR system, every component in a critical module is replicated three times, and majority voting ensures that the system keeps operating correctly even when a single component inside one of the modules fails.

**References**

Andrew S. Tanenbaum, Maarten van Steen, *Distributed Systems: Principles and Paradigms* (Chinese edition, translated by Yang Jianfeng et al.), 2004, Tsinghua University Press.
