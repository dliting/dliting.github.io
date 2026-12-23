---
slug: java-thread-interruption
title: "The Essence of Java Thread Interruption and Its Programming Principles"
date: 2009-05-26
series: Java Concurrency
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/4218105
  date: 2009-05-26
translated: 2026-12-23
---

Historically, Java did try to provide preemptive interruption, but it caused endless trouble — think of the now-deprecated Thread.stop, Thread.suspend, and Thread.resume discussed earlier. On the other hand, for the sake of robustness of Java application code, the language lowered the programming threshold, reducing the chance that programmers unfamiliar with the underlying mechanisms would inadvertently break the system.

Today, Java's thread scheduling provides no preemptive interruption; instead it uses cooperative interruption. In fact, the principle of cooperative interruption is very simple: poll a flag that indicates an interrupt. We can implement it ourselves in any ordinary piece of code. For example:

```java
volatile boolean isInterrupted;

//…

while (!isInterrupted) {
    compute();
}
```

But the problem with the code above is plain to see. When compute takes a long time to run, the interrupt cannot be responded to promptly. And with a polled flag, there is nothing you can do to interrupt blocking operations such as wait and sleep.

If we follow the same idea and want interrupts to be responded to promptly, the flag must be checked when the JVM schedules threads at the lowest level. And in fact, that is exactly what the JVM does. The following is excerpted from the source code of java.lang.Thread:

```java
public static boolean interrupted() {
    return currentThread().isInterrupted(true);
}

//…

private native boolean isInterrupted(boolean ClearInterrupted);
```

As you can see, isInterrupted is declared as a native method; its behavior depends on the underlying JVM implementation.

Internally, the JVM does maintain an interrupt flag for every thread. But application code cannot access this variable directly; it must operate through the following methods:

```java
public class Thread {
    // set the interrupt flag
    public void interrupt() { ... }
    // get the value of the interrupt flag
    public boolean isInterrupted() { ... }
    // clear the interrupt flag and return its previous value
    public static boolean interrupted() { ... }
    ...
}
```

Under normal circumstances, calling a thread's interrupt method does not immediately cause an interruption; it merely sets the JVM's internal interrupt flag. By checking the interrupt flag, the application can then do something special about it — or ignore the interruption entirely.

You might think: if the JVM offers only this rudimentary interruption mechanism, it has essentially no advantage over an application defining its own flag and polling it.

The main advantage of the JVM's internal interrupt variable is that, for certain situations, it provides a mechanism that simulates an automatic "interrupt trap".

When a thread executes a blocking call that involves thread scheduling — wait, sleep, or join, for example — and an interrupt occurs, the blocked thread throws InterruptedException "as quickly as it possibly can". That is why we can handle the interruption of blocking threads with the following code skeleton:

```java
try {
    // wait, sleep, or join
}
catch (InterruptedException e) {
    // some interrupt-handling work
}
```

As for "as quickly as it possibly can": my guess is that the JVM checks the interrupt variable in the gaps between thread-scheduling cycles, so the speed depends on the JVM implementation and on hardware performance.

However, for some blocking operations the JVM does not automatically throw InterruptedException — certain I/O operations and internal lock operations, for instance. For these, interruption can be simulated in other ways:

1. **Asynchronous socket I/O in java.io**: when reading from or writing to a socket, the read and write methods of InputStream and OutputStream block waiting, but they do not respond to a Java interrupt. However, once the Socket's close method is called, the blocked thread will throw a SocketException.
2. **Asynchronous I/O built on a Selector**: if a thread is blocked in Selector.select (in java.nio.channels), calling the wakeup method will cause a ClosedSelectorException.
3. **Lock acquisition**: if a thread is waiting to acquire an internal lock, we cannot interrupt it. But with the lockInterruptibly method of the Lock class, we can provide interruptibility while waiting for the lock.

Furthermore, in frameworks where tasks are separated from threads, a task usually does not know which thread will invoke it, and therefore does not know the interruption policy of the calling thread. So once a thread's interrupt flag has been set for a task, there is no guarantee that the task will actually be cancelled. Hence two programming principles:

1. **A thread should not be interrupted unless you know that thread's interruption policy.** This principle tells us not to call interrupt directly on threads owned by frameworks such as Executor; instead, cancel tasks through methods like Future.cancel.
2. **Task code should not make assumptions about what interruption means to the thread executing it.** This principle tells us that when general-purpose code catches an InterruptedException, it should not catch it and swallow it, but should instead rethrow it to the calling code.

In short, Java's non-preemptive interruption mechanism requires us to abandon the traditional preemptive mindset: understand the essence of the mechanism, and program with the corresponding principles and patterns.
