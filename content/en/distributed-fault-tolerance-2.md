---
slug: distributed-fault-tolerance-2
title: "Fault Tolerance in Distributed Systems (Part 2): Error Detection and Correction"
date: 2007-11-25
series: Distributed Systems
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/3026842
  date: 2007-11-25
translated: 2026-12-23
---

This series of posts is drawn from my notes on studying fault tolerance in distributed systems. Comments and discussion on these topics are welcome.

You can reach me at DLite@163.com.

---

Two basic strategies for dealing with errors have been worked out. One approach is to include enough redundant information in a block of data that the receiver can figure out what the data must have been — this is the error-correcting code strategy. The other approach also includes some redundant information, but only enough to conclude that an error has occurred, without being able to say which one — this is the error-detecting code strategy. Techniques that use error-correcting codes are commonly known as forward error correction.

Each technique has its own niche. On highly reliable channels, such as fiber optics, it is more sensible to use error-detecting codes and simply retransmit the occasional block that gets garbled. On channels where errors are frequent, such as wireless links, the best approach is to include enough redundancy in each block that the receiver can compute what the original data must have been.

## 1. Error Correction with Hamming Codes

Consider a block that is n bits long, containing m data bits and r redundant (check) bits, that is, n = m + r. An n-bit unit containing data and check bits is often referred to as an n-bit codeword. Given two codewords, say 10110111 and 11110110, we can determine how many corresponding bits differ: it is the number of 1 bits in the XOR of the two codewords. In this example, 2 bits differ:

```
10110111
11110110
-----------
01000001
```

The number of bit positions in which two codewords differ is called the Hamming distance. Its significance is this: if the Hamming distance between two codewords is d, then d single-bit errors are required to convert one codeword into the other.

(Note: as a matter of scientific terminology, Hamming himself preferred the initial letter of his name to be written lowercase: "hamming".)

In most applications, all 2^m possible data blocks are legal, but by virtue of the way the check bits are computed, not all 2^n possible codewords are used. Given the algorithm for computing the check bits, it is possible to construct a complete list of legal codewords, and from this list find the two codewords whose Hamming distance is the smallest. This distance is the Hamming distance of the entire coding scheme.

To detect d errors, you need a coding scheme with distance d + 1, because in such a scheme d single-bit errors cannot possibly convert a valid codeword into another valid codeword. To correct d errors, you need a coding scheme with distance 2d + 1, because in such a scheme even after d bits have been changed by an error, the original codeword is still the closest one.

Of the 2^n possible bit patterns, 2^m are the correct ones. If each pattern is allowed one bit error, then there are n + 1 possible encodings in total. Therefore, the lower bound on the number of check bits required to correct a single error is determined by:

```
(n+1)2^m ≤ 2^n
```

Since n = m + r, this can also be written as:

```
m + r + 1 ≤ 2^r
```

In fact, according to the method Hamming introduced in 1950, this theoretical lower bound is attainable. The bits of a codeword are numbered consecutively, starting from 1 at the leftmost bit, then bit 2, and so on. The bits whose numbers are powers of 2 (1, 2, 4, 8, 16, …) are the check bits. A single bit may take part in several parity computations. If we rewrite k as a sum of powers of 2 — for example, 11 = 1 + 2 + 8 — then only the check bits that appear in the expansion of k are used to check the data bit in position k.

Hamming codes can only correct single errors. Arrange k consecutive codewords into a matrix, one codeword per row. Normally, codewords are transmitted one at a time, from left to right. To correct burst errors, transmit the matrix one column at a time, starting with the leftmost column. Then when a burst error of length k bits occurs, at most 1 bit in each of the k codewords is affected. Since the Hamming code can correct one error in each codeword, the entire block can be recovered. In this way, kr check bits make km data bits resistant to a single burst error of length k or less.

## 2. Error-Detecting Codes

On systems where the error rate is very low — fiber-optic communication systems, for example — recovering data with error detection and retransmission is often more efficient than using error-correcting codes.

The first scheme that comes to mind is the parity bit. But if only a single parity bit is added to a block, then when a long burst error occurs, the probability that the error is detected is only 0.5, which is unacceptable. Using an approach similar to the one above, each block of data can be treated as a matrix n bits wide and k bits high; one parity bit is computed separately for each column and appended as an extra bottom row of the matrix, which is then transmitted one row at a time. The probability of detection then rises significantly. This scheme can detect any single burst error of length n or less, because only one bit per column is affected. Since the probability that any given column has a correct parity bit is 0.5, the probability that a damaged block is accepted as a correct block is 1/2^n.

Although that scheme is sometimes adequate, in practice another method is widely used: the polynomial code, also known as CRC (Cyclic Redundancy Check). The basic idea of polynomial codes is to treat a bit string as a polynomial with coefficients of 0 and 1. A k-bit block is regarded as the list of coefficients of a degree k−1 polynomial, with k terms running from x^(k−1) down to x^0. Polynomial arithmetic follows the rules of algebraic field theory, with everything done modulo 2.

When polynomial codes are used, the sender and the receiver must first agree on a generator polynomial G(X). Both the highest-order and the lowest-order bits of the generator polynomial must be 1. Suppose a frame contains m bits, corresponding to the polynomial M(x); to compute its checksum, the frame must be longer than the generator polynomial. The basic idea is to append a checksum to the end of a frame so that the polynomial represented by the augmented frame is divisible by G(x). When the receiver has received a frame with a checksum, it tries dividing it by G(x). If there is a remainder, an error occurred during transmission.

The checksum algorithm is as follows:

1. Let the degree of G(X) be r. Append r zero bits to the low-order end of the frame, so the frame now contains m + r bits, corresponding to the polynomial x^r·M(x).
2. Using modulo-2 division, divide the bit string corresponding to x^r·M(x) by the bit string corresponding to G(X).
3. Using modulo-2 subtraction, subtract the remainder from the bit string corresponding to x^r·M(x). The result is the frame to be transmitted, with the checksum appended; call its polynomial T(x).

Suppose that during transmission an error occurs, so that the receiver gets not T(x) but T(x) + E(x). On receipt, the receiver divides it by G(x) — that is, it computes [T(x) + E(x)]/G(x). Since T(x)/G(x) is 0, the result of the computation is E(x)/G(x). If the error polynomial E(x) happens to have G(x) as one of its factors, such an error will go undetected; otherwise, the error will be caught.

Several properties of polynomial codes:

1. No polynomial with an odd number of terms has x + 1 as a factor. Consequently, if x + 1 is chosen as a factor of G(x), all errors consisting of an odd number of single-bit errors can be caught.
