---
slug: nlang-0-13-0-containers-stdlib
title: "NLang 0.13.0: Value Comparison, Containers, and a Fuller Standard Library"
date: 2026-12-08
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172027388
  date: 2026-12-08
translated: 2026-12-24
---

NLang 0.13.0 brings five improvements to the language and its libraries: structs and containers now compare by value; `const` writes immutability into the type, and exceptions carry a cause; classes gain static members, initialized exactly once; arrays collapse into a single type, and reshaping no longer moves elements; the standard library splits into packages by responsibility, and the networking library becomes its own module.

The first four are language semantics; the last changes how the standard library is organized and touches existing code: `import builtins;` no longer works, and the concurrency and stream classes must be imported explicitly. The complete list is in the upgrade notes at the end of the post.

## 1. Value Comparison for Structs and Containers

For `==`, structs used to compare by reference; now they compare by value.

Nested structs are compared field by field, layer by layer: `string` fields compare by content, while reference-like fields — classes, arrays, interfaces, `func` — compare by identity.

For now structs support only `==` and `!=`; writing `<` or `>`, or comparing a struct with another type or with `null`, is a compile error.

```
import io;

struct Point {
    public int x;
    public int y;
}

int main() {
    Point a = Point{x: 1, y: 2};
    Point b = Point{x: 1, y: 2};
    int eq = 0;
    if (a == b) { eq = 1; }
    io.print("point eq: ${eq}");   // 1
    return 0;
}
```

Containers follow the same rules: when a `Dict` uses structs as keys it tests them by value, so two records with identical content land in the same slot.

When a struct is used as a generic type argument, every storage boundary deep-copies: a `Box<Point>` and the outer variable cannot affect each other.

Function values placed in containers are compared by identity as well: target, receiver, and formal parameters must all match before two values count as the same function.

Applying operators to a bare type parameter inside a generic body used to compile — `==` compiled to a raw slot comparison, a silent error for `string` and struct instantiations. Such uses are now always a compile error, which names the operator; for now, comparing requires converting to a concrete type first, written `item as string == "a"`. Storing and passing `T` values is unaffected.

Once equality semantics change, all previously compiled modules must be rebuilt: the new loader rejects the old artifact format. One place in the new format does not copy — `T`-to-`T` field moves inside a generic class body, such as `item = other.item`, move the record itself.

Assigning a struct to a class field, or filling one with a brace initializer, used to write the same data as the source record; both now deep-copy.

## 2. const Types and the Exception Chain

`const class` and `const struct` write immutability into the type: mutations are intercepted by the compiler, where before there was only a comment convention.

Instance fields of a const type may be written only in its own constructor and field initializers; writing them anywhere else is a compile error.

const also constrains inheritance. A const base class cannot have a mutable subclass, and a const subclass cannot inherit from a mutable base — only the root `Object` is exempt.

Field types carry one more layer of restriction: for now, array fields and non-const class and interface fields cannot yet be declared in a const aggregate, and container element types must be immutable.

Reading a `List` or `Dict` field of a const aggregate yields a shallow copy; mutating the copy does not affect the original container.

The built-in exception family is rewritten as const classes. Writes like `e.message = "x"` no longer compile; user exceptions are written `const class MyError : Exception`, with extra data placed in the constructor and forwarded through `super(msg)` or `super(msg, cause)`.

Exception constructors take an optional `cause`, with the signature standardized as `Exception(string message, Exception cause = null)`, and the built-in subclasses follow the same signature. `cause` is read-only, with no after-the-fact setter, so the chain cannot form a cycle.

Runtime output becomes chained. For an uncaught exception the top line is `Runtime error: <Type>: <message>`, followed by one `Caused by: <Type>: <message>` line per layer down the chain; a failure spawned off and never observed reports the same chain at process exit.

```
import io;

const class Config {
    public string env;
    public Config(string e) { this.env = e; }
}

int main() {
    Config c = Config("prod");
    io.print("env: ${c.env}");
    try {
        throw Exception("db missing key 'x'");
    } catch (Exception e) {
        throw Exception("startup failed", e);
    }
    return 0;
}
```

The backtrace in the output keeps only the file name:

```
env: prod
Runtime error: Exception: startup failed
Caused by: Exception: db missing key 'x'
Backtrace:
  at main (demo.n:14)
```

## 3. Static Class Members and Lazy Initialization

A `static` field gives the type one piece of storage, shared by all methods, instances, and modules that reference it; before, counts of this kind could only live in a global object.

```
import io;

class Counter {
    public static int created = 0;
    public static const int LIMIT = 10;
    public Counter() { Counter.created = Counter.created + 1; }
}

int main() {
    Counter a = Counter();
    a = Counter();
    io.print("created: ${Counter.created}");   // 2
    io.print("limit: ${Counter.LIMIT}");       // 10
    return 0;
}
```

The three kinds of static quantity each land their own way: a static field's storage belongs to the type, not to any instance; `LIMIT` folds at compile time and occupies no storage; a `static` local variable keeps block scope, with a single piece of storage.

Static field initialization follows three rules. It runs only when a static member is first used, and runs exactly once; on a concurrent first use, one context performs it while the others wait; if initialization throws, the exception propagates to the point of first use and the state resets, so the next use retries.

Three further boundaries apply. Reading a static field that has an initializer from inside an initialization that is itself waiting throws `InitializationException`, with the location recorded at the read; a `static const` that cannot fold goes down the same lazy-initialization path and is read-only after initialization, interface constants may carry any declared type, and this is equally legal across modules; static local variables at top level and in generic contexts remain a compile error for now.

Static slots link across packages by qualified name, and the lazy-initialization rules hold unchanged across imports. The import graph must therefore be acyclic: a cycle is an error, and the diagnostic lists every package on the cycle. Static slots are GC roots for the lifetime of their module, and `ndb`'s `i statics` view lists each slot with its initialization phase.

On a concurrent first use, lazy initialization once had a defect: the array registering waiters was unguarded, and growing it could leave the waking side holding a stale buffer — the initializer might run twice, or the heap might be corrupted. Registration and the writes to suspension state now sit in the same critical section.

## 4. A Unified Array Type and Views

Array type declarations such as `int[]`, `int[,]`, and `Array<float>` used to be distinct types; they are now one type, and the brackets are just a rank annotation.

The annotation is checked only where a value crosses a boundary — assignment, argument passing, and return; a mismatch throws a catchable `InvalidCastException`, and the diagnostic gives both ranks.

`as int[,]` reads a value per its annotation, `rank()` reads out the dynamic rank, and `Array(dims)` constructs by rank at runtime.

`reshape` and `transpose` return views: writing a view writes the source. Only when the elements are not in row-major order does `reshape` currently have to materialize a dense copy first.

Slice subscripts (`m[1:3, :]`) return views, negative endpoints count from the tail (`a[:-1]`), a negative step reverses (`a[::-1]`), and mixing slices with scalar subscripts drops the scalar axis from the result.

Element-wise operations broadcast right-aligned, and `tensor.broadcastTo(a, dims)` yields a zero-stride view; writing through it throws a catchable error that suggests using `reshape` to get a dense copy instead.

```
import io;
import tensor;

int main() {
    int[,] m = [[1, 2, 3], [4, 5, 6]];
    int[,] t = tensor.transpose(m);
    t[0, 1] = 40;
    io.print("m[1,0]: ${m[1, 0]}");   // 40
    return 0;
}
```

An array is itself a plain `Object`: storing one in an `Object` variable or field boxes nothing, and `toString` and equality dispatch directly on the array; use `as int[]` to get the original type back.

Serialization covers arrays and views as well: a view is written out as a dense copy, and `io.readArray()` reads it back.

Whole-file binary reading gains `fs.readBytes` and `fs.readFloats`; the latter decodes the little-endian encoding written by `FileStream.writeFloat`, capped at 16 MiB per file.

The operations filled in so far are `full`, `exp`, `log`, `max`/`min`, `concat`, and `sum`, with parameters and return values all flowing through this unified type.

The MNIST multilayer perceptron is the acceptance program for this capability: a 784-64-10 network trained on a 2000/1000-record subset, a held-out accuracy gate of 0.85, first measured at 0.897; file order is fixed and initialization is seeded, so reruns agree.

Three defect classes were also fixed: arrays living in `Object` slots getting swept by the GC, the virtual machine crashing when an `Object`-typed field is written according to its static type, and cycles that reach back through an array field being unable to enter serialization.

## 5. The Networking Library as a Standalone Module

`net` is a standalone native module, located and loaded only on first use; the virtual machine itself carries no networking code.

| Entry point | Capability | Notes |
| ------------------------- | ------ | ----------------------------------------------------------------------- |
| `TcpListener`/`TcpStream` | Connections and byte streams | Timeout on every call, bounded `writeAll`, half-close with `shutdownWrite`, `setNoDelay`, `setKeepAlive`, and buffer options |
| `UdpSocket` | Datagrams | connect/send/recv; broadcast and multicast; adjustable buffers |
| `net.ping`/`IcmpSocket` | Reachability | Retries echo requests until the deadline; reachability and round-trip time |

The blocking interfaces suspend virtual threads, not OS threads, so thousands of connections can wait at once even when only one OS thread is available.

Hostname resolution goes to a resolver thread pool: the caller suspends while resolution runs, and the resolved addresses are tried one by one, moving on when one fails to connect.

Underneath this suspension sits `io.parkForIo(fd, events, deadlineMs)`, which waits until the descriptor is ready or the deadline arrives. Any native library holding file descriptors can use it; the networking library is its first user, and the origin of the model is covered in [Part 1](https://blog.csdn.net/DLite/article/details/169451720).

On the same direction of the same socket, only one operation is allowed at a time for now; starting a concurrent read or write throws a `SocketException` outright, so two operations never race over the same stream of bytes. Failures throw `SocketException` or `TimeoutException`, both subclasses of `IOException`.

`SocketException.errorCode` carries the OS error number — on Windows that is the Winsock code, 10061 for connection refused — and is 0 when there is no system error. The message text follows the system language, and every platform's wording ends with the stable anchor `(error N)`: programs branch on the number, rather than guessing meaning from the text.

Two platform differences were evened out: the `bind` accept-queue depth became a parameter, defaulting to 512, and an overlong UDP datagram is truncated to its declared length instead of throwing.

The write path also shed a defect: per-stream write progress was not reset after a write expired, so the write immediately following silently skipped a stretch of leading bytes.

Examples shipped with the package: an echo server and client, UDP echo, ping, a minimal HTTP/1.0 server, and a 1000-connection concurrency benchmark. Below, the server and client run in the same process:

```
import io;
import thread;
import net;

class Echo {
    public TcpStream conn;
    public void run() {
        conn.write("echo:" + conn.readLine(5000) + "\n");
        conn.close();
    }
}

int main() {
    TcpListener srv = TcpListener.bind("127.0.0.1", 0);
    TcpStream cli = TcpStream.connect("127.0.0.1", srv.localPort(), 5000);
    Echo e = Echo();
    e.conn = srv.accept(5000);
    Thread t = thread.spawn(e.run);
    cli.write("morning\n");
    io.print("server says: " + cli.readLine(5000));
    thread.join(t);
    srv.close();
    return 0;
}
```

```
server says: echo:morning
```

## 6. The Standard Library Split by Responsibility

The standard library's classes move into their own packages by responsibility; the only packages auto-imported at every build are now `lang` and `containers`.

Synchronization primitives go to `concurrent`: `Mutex`, `ReentrantMutex`, `Semaphore`, `AtomicInt`, `Channel<T>`, and `WaitGroup`.

Threads and asynchronous results go to `thread`: `Thread`, `Future<T>`, `Promise<T>`, and the `thread.*` functions.

The built-in package `builtins.n` splits into two predefined packages: `lang` carries the exception family, the root of the hierarchy `Object`, and the declaration surface of `String`/`Array`, while `containers` carries `List<T>` and `Dict<K,V>`.

`import builtins;` is now an unknown package — deleting the line is all it takes. A project's own `lang.n` or `containers.n` can stand in for the predefined package of the same name.

The stream classes join the `io` package: `ByteStream` and `FileStream` require `import io;` before use.

The method surface of `String` and `Array` becomes source-declared classes in the predefined packages, and calls check argument types against the declaration: `string.equals` accepts only `string` or `null`, and a `null` argument matching a `string` parameter reads as the empty string.

In the predefined packages `String` and `Array` exist as declarations only: `String` cannot yet be used as a type, and `Array` must carry type arguments, written `Array<float>`.

Names brought in by an explicit `import p;` may be used bare or qualified; a wildcard import allows qualified use only.

When a package-level free function is called bare, the compiler emits a note giving the qualified spelling. Library package root names are reserved: `using concurrent = int;` is a compile error; a root-level user class sharing a name with a class from an imported package no longer shadows silently — it reports a redefinition error.

## 7. Parser, Containers, and Documentation

Glued closing angle brackets in generic type arguments (`Box<Box<int>>`) now split apart in every type position — local declarations, parameters, and fields. Statement-level syntax error recovery clears the type-argument nesting depth, so one malformed line no longer breaks the `>>` later in the same file.

`List<T>` and `Dict<K,V>` gain `copy()`: a shallow copy — the container is new, while the elements still point at the original objects.

The two reference manuals merge into one: `language-spec/` retires, its content moves into `specification/`, clauses can be cited by §, and the text on user generics is filled in.

Six spots where the specification and the implementation disagreed are rewritten to follow the implementation, covering the concurrency execution model, the order of `Dict.keys()`, the exception backtrace format, and `bool` conversion. In debug builds of the compiler and the virtual machine, a failed assertion prints a stack dump before aborting.

## Upgrade notes

1. Rebuild all artifacts. The loader rejects the old format; both `.ncu` and `.npkg` must be regenerated with the new compiler.

2. Delete `import builtins;`. The predefined package has split into `lang` and `containers`, so this line now names an unknown package.

3. Import the concurrency and stream classes explicitly. `Mutex` and `Channel<T>` are in `concurrent`, `Thread` and `Future<T>` are in `thread`, and `ByteStream` and `FileStream` are in `io`.

4. `reshape1` through `reshape8` retire in favor of `reshape`; write `-1` for the axis whose size is left open.

5. `==` on a bare type parameter inside a generic body no longer compiles — convert with `as` to a concrete type first; `const` on a function declaration errors out outright.

6. Exception objects are immutable. Writes like `e.message = ...` no longer compile; for extra data, write your own `const class` and place it in the constructor.

7. `String` cannot be used as a type; `Array` must carry type arguments.

8. Assigning a struct to a class field, or filling one with a brace initializer, now deep-copies in both cases.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

The above corresponds to NLang 0.13.0; every example in this post was run with the released binaries, and later versions may adjust things; earlier versions are on the releases page.
