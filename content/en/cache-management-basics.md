---
slug: cache-management-basics
title: "Basic Problems in Cache Management"
date: 2009-07-22
series: Concurrency
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/4371758
  date: 2009-07-22
translated: 2026-12-23
---

A cache is, in essence, the same piece of data stored in more than one place. Examples abound:

- the CPU cache between the processor and memory;
- data mapped simultaneously into the address spaces of two processes — shared memory being the typical case;
- the same business data living both in a database and in memory, as in O-R mapping;
- data held on two servers at once — cluster-wide configuration information being the classic example.

## 1. Simple Problems That Can Arise When a Cache Is Accessed

### 1. Consistency of data shared between processes/threads within the same storage space

For example, suppose a data structure representing a name is shared by two threads, A and B:

```c
struct name {
    char* first;
    char* last;
}
```

Suppose thread A wants to modify the name. The steps are:

1. modify name.first;
2. modify name.last.

If thread B reads name between step 1 and step 2, it will end up with a "first name" and a "last name" that do not match each other.

### 2. Consistency of data across different storage spaces

Take the same data as above, but this time assume one copy lives in memory and another in the database. If thread A wants to modify the name, the steps are:

1. modify the name data in memory;
2. save the data to the database (i.e., modify the name data in the database).

Again, if between step 1 and step 2 thread B first reads name from the database and then compares it with name in memory, it will discover the inconsistency.

Although both of the problems above appear to be consistency issues caused by different storage spaces (different regions of memory; memory versus database), they are actually different in nature: problem 1 is a consistency problem between two pieces of related data, whereas problem 2 is a consistency problem of the same piece of data across different storage spaces.

## 2. Lines of Attack

### 1. The Copy-on-Write approach

For data shared by multiple threads, if one thread wants to modify the data, the steps are:

1. make a copy of the data D to be modified, as thread-private data D′;
2. apply the desired modifications to D′;
3. check whether D has not been modified by any other thread between step 1 and now. If it has not, replace D with D′; otherwise start over from step 1.

Step 3 is really a CAS (Compare-and-Set) process and must be an atomic operation. The procedure above is usually written as a loop:

```c
while (true) {
    D' = copy(D);
    modify(D');
    if (CAS(!modified(D), D'))
        break;
}
```

### 2. The locking approach

For data shared by multiple threads, if one thread wants to modify the data, the steps are:

1. acquire an exclusive (X) lock on the data D, preventing other threads from accessing it;
2. modify the data D;
3. release the lock on the data D.

Approach 1 is what is known as a lock-free structure; compared with approach 2 it offers somewhat higher concurrency performance, but at the price of correspondingly higher complexity. Moreover, approach 1 can usually also be simulated with a locking mechanism, just with the lock held for a very short time; this is usually called a spin lock.

The two approaches share a common root: both guarantee that the shared data cannot be accessed by other threads until its modification is complete.

## 3. Slightly More Complex Cache-Management Problems

### 1. Consistency of hierarchically structured data

In the data structures below, struct name is a member of struct person:

```c
struct name {
    char* first;
    char* last;
}

struct person {
    int id;
    struct name full_name;
}
```

If we update person's data under a lock, we have to consider whether person.full_name should be locked as well.

### 2. When to write cached data back

For some piece of information that must be stored in two storage media, we must consider when to synchronize the data between the two stores: synchronizing between memory and the database; between memory and disk; between the CPU and memory.

### 3. Transparency of the buffering

Here two questions must be considered first.

**1) Does introducing the buffering mechanism, compared with having no buffer, require exposing more interfaces to the outside?**

Consider the effect that a lock mechanism introduced for consistency has on the programming interface. The most straightforward scheme requires the programmer to perform explicit "lock/unlock" operations:

```c
lock(d);
*d = new_value;
unlock(d);
```

The alternative is not to expose the locking to the outside at all, and let the framework do it internally:

```c
change(data* d, data new_value) {
    lock(d);
    *d = new_value;
    unlock(d);
}
```

Although the latter scheme looks more advanced, for fairly complex data structures it requires the data being modified to implement a deep-copy interface.

**2) Must the data be synchronized on every modification?**

For a fairly complex data structure, we often modify only part of it at a time. For example:

```c
name.first = "Tom";
/* do some other work */
/* … */
name.last = "Smith";
```

Sometimes, if every partial modification triggers a synchronization, writing the data in scattered pieces is not only more cumbersome, but also less efficient than writing in batches. Letting the buffer-management mechanism decide when to write the data may be both convenient and efficient. But this raises new problems too: on the one hand it is more complicated to implement; on the other hand, if the system crashes, data still sitting in the buffer unwritten may be lost.

And that leads to further mechanisms: write-back, write-through, write-ahead logging, checkpoints, and other such new concepts and techniques.
