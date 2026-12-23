---
slug: network-byte-order-conversion-optimization
title: "Optimizing Byte-Order Conversion in Network Programming"
date: 2011-02-16
series: C/C++ Programming
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/6187351
  date: 2011-02-16
translated: 2026-12-23
---

As is well known, platforms differ in the byte order of memory accesses — the so-called big-endian and little-endian layouts. Therefore, to build portable communication programs, the usual practice is to standardize on big-endian as the network byte order and convert to host order as needed at the host end, using the `ntoh*` and `hton*` families of macros or functions.

From an efficiency standpoint, however, this is somewhat wasteful for homogeneous platforms. On the x86 platforms we see every day, for example, each exchange makes the sender first convert data from little-endian to big-endian, and the receiver convert it back — the equivalent of two rounds of wasted work. And sometimes, even on heterogeneous platforms, if these conversions are implemented as function calls, they are wasted work.

So for homogeneous platforms we can consider a non-traditional optimization. ACE's `CDR_Stream` embodies exactly this design idea: the macro constant `ACE_ENABLE_SWAP_ON_WRITE` decides at compile time whether byte-order conversion happens at all, and by default it is off — no conversion. (The original post included sample code here, which is no longer available.)

Of course, as long as heterogeneous platforms must interoperate, byte-order conversion is necessary. But even then there are two options. One is the traditional approach: normalize all communication data into network byte order. The other is to perform no conversion on send, have the sender declare its own byte order, and let the data travel over the wire still in host byte order while the receiver decides whether to convert. That raises the question of where to put the byte-order marker. The example in the classic ACE tutorial *C++NPv1* places it in the first byte of every packet header. That works, but it costs an extra byte in every packet header.

A still more efficient refinement of the marker approach is to identify and negotiate the byte order once, at connection setup. We can agree in the application protocol that the first packet sent after a connection is established carries the network byte-order information, and no later packet repeats it. This optimization is sound because no known platform changes its native byte order at runtime, and none is expected to in the foreseeable future.

Optimization tends to bring constraints and complexity, and this one is no exception: it requires every communicating endpoint to adopt the new byte-order marking protocol. And here we must remember to consider implementations in different languages.
