---
slug: generics-impl-3-runtime-safety-net
title: "Generic Types in NLang (Part 3): The Runtime Safety Net"
date: 2026-11-14
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170770343
  date: 2026-11-14
translated: 2026-12-24
---

When generics are implemented with shared code, a template needs only one set of basic metadata, yet it can produce a large number of distinct instantiations. Whether the runtime can tell those instantiations apart depends entirely on which metadata the runtime can get at.

The analysis below uses NLang as an engineering sample of the dictionary route (type information kept outside the code as metadata), separating what holds for generics in general from what belongs to this sample's implementation alone; unfamiliar terms can be looked up in the appendix at the end. This post continues where the previous two left off:
[Generic Types in NLang (Part 1): Choosing a Model](https://blog.csdn.net/DLite/article/details/170242246) settled the generic model,
[Generic Types in NLang (Part 2): Instantiation Sharing](https://blog.csdn.net/DLite/article/details/170657445) stored the type arguments as runtime data; here we look at where that data actually gets used in the safety checks.

## 1. One Body of Code, Many Types

Before generics, the virtual machine's runtime checks came in exactly two kinds: a class cast compares class metadata (the runtime entry that describes a class, equivalent to the JVM's Klass or .NET's MethodTable), walking up the superclass chain when needed; an array subscript looks up the length, and out of range throws a catchable exception. Both are cheap — the instruction carries a table index, and the check is a table lookup plus a chain walk.

The contradiction lives at the class-metadata layer. The code compiles once, so a generic template has exactly one class-metadata record at runtime; its instantiations, though, can number arbitrarily many, and `Box<int>` and `Box<string>` land on the same record. If the check stops at this layer, the two instantiations cannot be told apart: casts pass unconditionally, exceptions are caught by class metadata, and nothing distinguishes one instantiation from another.

Among the implementation routes for generics, monomorphization was already discussed in the previous posts: it changes only how many copies of the code exist, not how a decision is made, and it does not change what the runtime can see, so it does not get its own column here. The three remaining routes decide which type information the runtime can see, and each answers the contradiction above in its own way:

- Erasure keeps no type arguments at runtime and admits the instantiations cannot be told apart. The check degrades to the bare class, and errors are deferred to the moment an element is actually used.
- Reification builds a separate runtime type per instantiation, so they are distinguishable. The check becomes "are these two types the same one".
- The dictionary keeps one copy of the code and stores the type arguments separately as runtime data; they are distinguishable, at the price of one extra store and a table lookup.

The three routes answer the three decision points in their own ways; the conclusions and the reasoning behind them are listed together at the end. **In the NLang sample implementation, the storage scheme is as follows:** one generic template registers exactly one class-metadata record, under the template's unqualified name, shared by all instantiations. How type arguments are represented and deduplicated was settled in [Generic Types in NLang (Part 2): Instantiation Sharing](https://blog.csdn.net/DLite/article/details/170657445): descriptors are organized by canonical name and interned process-wide, so equality reduces to a pointer comparison. The details unfold below, decision point by decision point.

The instruction side carries two kinds of information. At positions where the compiler can spell out the complete name at compile time, it carries an index into the descriptor table, which ships with the module as its instantiation manifest; at positions whose spelling contains a type parameter that the compiler cannot resolve at compile time, it carries a type-argument binding record, and the runtime spells the name out on the spot from it.

All three of these are concrete ways of working the dictionary route, and the side table among them is a table laid out cell for cell parallel to the heap, storing each object's type identity. "Keep a second copy of the metadata" is the general idea; concretely it lands two ways: the type information can attach to the object (object header, external side table), or it can stay completely unbound from the object and travel with each call as a hidden parameter. Different implementations pick different schemes.

## 2. Object Casts: Can the Type Arguments Be Seen?

In the downcast scenario, whether the runtime can check the generic arguments at all directly decides when a type error surfaces: does the cast itself trigger the error, or does it stay hidden until a later element read or method call?

The three routes give very different answers. Erasure can only see the bare class; reification can see each instantiation, because every instantiation is itself a runtime type; the dictionary route depends on what the metadata records — record the canonical name and the arguments are findable, record only the template name and you see just the bare class.

The difference is starker once the cast target itself involves a `T`. Java's `(T) o` compiles, but the runtime checks only against `T`'s bound, and a bound of `Object` amounts to no check at all; C#'s `(T) o` checks against the real type of that instantiation.

The same thing written once in Java and once in C# comes out differently. The Java version compiles, and the problem waits at the read:

```
List<Integer> li = new ArrayList<>();
li.add(42);
Object o = li;
List<String> ls = (List<String>) o;   // only a compile-time warning; the cast passes at runtime
String s = ls.get(0);                 // ClassCastException thrown here
```

The C# version throws right at the cast itself:

```
List<int> li = new List<int>{42};
object o = li;
List<string> ls = (List<string>)o;    // InvalidCastException thrown on the spot
```

The whole difference comes down to whether the cast step performs the check at all.

> Note: inside a generic function, Go does not allow a type-assertion target to be assembled from the function's own type parameters; an instantiation written with fixed concrete arguments can be used in a type assertion normally.

The NLang sample belongs to the "record the canonical name and you can check" camp. The most direct example is an instantiation whose name the compiler can spell out in full:

```
class Box<T> {
    public T value;
    public Box(T v) { value = v; }
}
Box<int> bi = Box(7);
Object o = bi;
Box<int> same = o as Box<int>;          // passes, value reads back 7
Box<string> other = o as Box<string>;   // type mismatch, cast exception thrown
```

When the types do not match, a cast exception is thrown, and its message shows both the expected and the actual instantiation types, not just the bare class name.

The comparison never involves string comparison. `Box<string>`'s spelling can be spelled out in full at compile time, so after interning it is the one and only descriptor for that name in the process, and the instruction carries nothing but its table index; the copy carried by the object being cast is read from the side table — whatever type the i-th object on the heap has, cell i of the side table stores that descriptor. The copy just read has been interned as well, so it comes down to comparing two pointers: equal passes, unequal throws.

This is how "every object carries its type identity with it" lands in NLang. Other implementations land it differently: the JVM puts the class pointer in the object header, .NET puts the MethodTable pointer there, and both attach type identity to the object instance; Go's generic implementation does not put the dictionary in the object at all — it travels as a hidden parameter with the call. Location and form differ from implementation to implementation; the one common point is that the type identity has to have somewhere it can be retrieved from.

One caveat about `as` in the sample language: a failed cast throws directly, close to Java's cast operator; C#'s `as` returns `null` on failure for reference types, so the two do not mean the same thing — do not read the examples with C# instincts.

The more complicated case is a `T` inside the cast target. Written `Box<T>`, where `T` is the type parameter of the generic that the cast expression sits in, the target is not settled at compile time, and the comparison reference only takes shape when the call happens:

```
class Holder<T> {
    public Object recast(Object o) { return o as Box<T>; }
}
Holder<int> h = Holder();
h.recast(bi);        // passes, the object goes back out unchanged
Holder<string> h2 = Holder();
h2.recast(bi);       // type mismatch, cast exception thrown
```

The same method body, with the two instantiations each following its own decision path. The comparison reference only takes shape at call time, because the `T` in the target is unknowable at compile time; at such positions NLang's instructions carry a type-argument binding record, which says "template name Box, type argument taken from position 0 of the frame descriptor".

The frame descriptor arrives with the call frame. The runtime spells the comparison line out from the type-argument binding record, then compares against it. What the sharing model saves is code copies; the cost moves to execution time: every run of the same method body spells the comparison reference out once first.

`o as T` degrades the target to the type parameter itself. There is no instantiation descriptor to compare against now; what gets checked is the kind of the argument in `T`'s position of the frame descriptor. If the argument is `int`, the object must be a boxed integer (boxing: turning a scalar value into a heap object), and on the way through it is unboxed (unboxing), the bare value handed straight to the `T` slot; wrong kind, cast exception.

```
class Caster<T> {
    public T value;
    public Caster(T v) { value = v; }
    public void keep(Object o) { value = o as T; }
}
Caster<int> c = Caster(0);
Object n = 3;
c.keep(n);           // passes, value equals 3 after unboxing
Object s = "ab";
c.keep(s);           // type mismatch, cast exception thrown
```

The null handle is a special case: `null` casts to any type, the result is still `null`, and `o as T` passes straight through without checking kinds.

The cast scenario illustrates one core rule: the granularity of runtime checking is decided by the metadata that can be read. The same trade-off logic shows up in the design of exception dispatch.

## 3. Exception Catching: Can Dispatch See the Type Arguments?

When a generic exception object is thrown, the question is whether exception dispatch can match catch clauses at instantiation granularity. That capability is not decided by the generic syntax itself but by which part of the metadata the matching logic reads: read only the base template's class metadata, and different instantiations cannot be told apart; read the instance metadata, and instantiation-granularity matching can be done.

Java imposes a two-layer restriction. The first layer is on the class declaration: the language does not allow a generic class to extend `Throwable` directly or indirectly, so `class Boom<T> extends Exception {}` does not compile in the first place — a generic exception class cannot be built. The second layer is the shape of catch: JLS §14.20 requires the catch parameter to be a reifiable type, one whose runtime shape is fully determined. `List<String>` after erasure does not meet that bar, and `catch (List<String> e)` is rejected at compile time as well; all that passes are the bare class and forms like `catch (List<?> e)`. Both layers rest on the same reason: what dispatch cannot do, the language does not allow you to write.

C# does the opposite, and `catch (Boom<int> e)` is legal. There is no ban on generic classes extending `Exception`, and reification generates an independent runtime `Type` object for every instantiation, so dispatch can read the instantiated identity — write it and the machine honors it.

The dictionary route is a different situation: the descriptor already exists; the question is whether dispatch chooses to read it.

**The NLang sample implementation makes an engineering trade-off: the instance metadata sits on the object, and the exception dispatch logic simply chooses not to read it.** Dispatching by instantiation is technically possible; the cost is one more layer of metadata read on every exception match, plus an exception table that must also support registering by instantiation. So exception matching compares only class metadata, and the language layer accordingly bans catching a generic instantiation exception directly.

The result is counterintuitive: the intuitive move is to fill the exception class's arguments and catch one instantiation on its own. The example below uses the sample language's `const class` syntax to declare an immutable exception class, whose fields cannot change after construction; `Exception` itself is a `const class`, and the compiler requires subclasses to declare it the same way:

```
const class Boom<T> : Exception {
    public T value;
    public Boom(T v) { super("boom"); value = v; }
}
try {
    Boom<string> b = Boom("x");
    throw b;
} catch (Boom<int> e) {
    // meant to handle just the int-filled one
}
```

The compiler rejects `catch (Boom<int> e)` outright, with a message saying that exception dispatch uses only the template's class metadata and cannot distinguish different instantiations.

The template row in that message is exactly the class-metadata record registered under the unqualified name. Dispatch compares class metadata, concretely in three steps. A try statement first compiles into an exception table whose every row registers one class-metadata number. On a throw, the object's own class-metadata record is compared row by row, counting a hit via the superclass chain, and the first hit takes over. A generic class has exactly one class-metadata record, the table rows hold nothing but class-metadata numbers, and no descriptor participates from start to finish — whether the copy on the object is readable has no bearing on the match.

So were `catch (Boom<int> e)` allowed, throwing a `Boom<string>` would land in this catch all the same, and "handles int only" would be a name without the substance. The rule is not about dodging trouble; it is that the check it promises cannot actually be performed.

The bare template name does not work either: `catch (Boom e)` is rejected too — a generic declaration must supply type arguments at every use position, and catch is no exception, so there is no raw-type loophole here as Java left itself. What remains legal to write in a catch is non-generic `Throwable` subclasses — the branches under `Exception` and `Error`.

To catch generic exceptions, give the exception class a non-generic base class and have catch capture the base (below only the class declarations and the catch clause are listed; the try is written as usual):

```
const class BoomBase : Exception {
    public BoomBase(string m) { super(m); }
}
const class Boom<T> : BoomBase {
    public T value;
    public Boom(T v) { super("boom"); value = v; }
}
catch (BoomBase e) {
    // Boom<int>, Boom<string>, every instantiation lands here
}
```

Dispatch walks up the superclass chain, every instantiation derives from this base, and one catch takes them all. The cost is one extra base class; and `e.value` cannot be read in the catch either, because `e`'s static type is `BoomBase` — the base carries no type argument and has no such field on it. To separate instantiations, cast first with `e as Boom<int>` and then read — which invokes the cast check from the previous section, and a wrong cast still throws.

When the machinery does not support some granularity, a language has three roads: improve the machinery, let users add a layer themselves, or do not offer the capability at all. NLang picks the third; catching a generic exception goes through that non-generic base class from the last paragraph.

What follows: whether catching at instantiation granularity is possible is decided not by whether instance metadata exists, but by whether the exception dispatch logic chooses to read it.

## 4. Runtime Failures: Why Two Layers Are Necessary

Beyond casts and exception catching, the entire metadata machinery of shared-code generics depends on several runtime invariants, and that brings out one more general design principle: layer runtime errors, separating the errors left to business code from the failures internal to the runtime.

After a runtime failure, two kinds of situation must first be separated: which ones allow the business program to catch and resume execution, and which ones mean the virtual machine should terminate the process outright. That boundary is set by the nature of the error itself, not by which stretch of code it happens in. Mistakes the program itself made belong to the user to catch; when the implementation's own invariants are broken or resources are exhausted, catching them accomplishes nothing — running on only spreads the problem.

The most common move is wrapping the whole piece of logic in a `catch (Exception e)`. It can capture a cast failure, but it cannot keep the program running after a stack overflow: in Java `catch (Throwable)` really does scoop up `Error` as well, yet once caught there is usually nothing left to salvage, and the process leaves regardless. Where that line is drawn is not a matter of code style but of where responsibility belongs.

NLang splits two layers. The misses above all throw cast exceptions that business code can catch: the program can catch and recover. A cast is a guess that may miss, and a miss goes through exception handling, which is part of the normal flow.

The other layer is not in the exception table: one class of situation represents abnormal internal state of the virtual machine — an instruction meets stored content it did not expect, or recursion depth touches its limit. These count as internal runtime failures; the diagnostic information is aimed at the implementation's developers, never thrown to user code as a business exception, and the process terminates directly.

The dividing line falls on "whose mistake it is". A missed cast: the fault lies in the program's judgment or input, and after catching it the program still has something to say. Content in a slot disagreeing with the kind an instruction expects: the virtual machine itself has gone off the rails, and going further only carries the error into other objects. Recursion depth reaching its limit: resources ran out; the program did nothing wrong, but the virtual machine can no longer continue. Of the three, only the first still has room to "keep going".

Java layers the same landscape: the `Error` branch stands for serious problems a reasonable application should not try to catch, and within it `VirtualMachineError` subclasses specifically mark faults where the virtual machine is corrupted, its internal implementation has gone wrong, or resources are exhausted; catching and handling such faults is generally not recommended. .NET makes stack overflow a failure that cannot be caught at all. Both of their splits line up roughly with NLang's two layers. This line did not come out of generics; the virtual-machine field has always drawn it by the nature of the error.

For this implementation of generics, this layer matters more than usual. The properties the last sections lean on — after interning, the same name means the same pointer; the side table runs cell for cell parallel to the heap; `T` slots are handled by conservative scanning — are all meant to hold always; a violation means the implementation itself is broken, not that some program was written wrong. Such violations do not surface as exceptions that can be caught; they halt directly, and the assertions in Debug builds intercept them even earlier.

This layering rule is not unique to generics, but shared-code generics lean so heavily on a series of runtime invariants that the constraint becomes especially critical here.

## 5. Closing

Combining the three scenarios — casts, exception catching, and the layering of runtime failures — the behavior of the different implementation routes is collected in the table below:

| Decision point | Java (erasure) | C# (reification) | NLang (dictionary-route engineering sample) |
| --- | --- | --- | --- |
| Object cast: can the type arguments still be told apart | only the bare class; a wrong cast surfaces at the element read | each instantiation is its own runtime type, compared by type object directly | compares instantiation descriptors; after interning, the same name means the same pointer |
| Casting through a type parameter: the target contains `T` inside a generic function | erased to `T`'s bound, only the bound's shape is checked | the runtime type is already there, look it up directly | the type-argument binding record spells out the reference on the spot; when the target is just `T`, the frame descriptor's kind is checked |
| catch: can you catch by instantiation | reifiable types only, so instantiations cannot be written either | distinguishable, so it can be written | compares class metadata only, instantiations are banned |

The C# column states conclusions only; the core reason behind them is that the reification route generates independent runtime type metadata for every instantiation. So type objects can be compared directly, and writing catch by instantiation also lands on the runtime. The finer behavior is in the respective specifications; this table stops at the "can it or can it not" level.

The same question, three answers, three bills. NLang writes the type arguments into runtime data and completes the decision at the cast itself, at the cost of reading one piece of external metadata at every decision point. Java erases the arguments, keeps the runtime overhead minimal, and can only push the cost onto element access. C# makes every instantiation a real runtime type, so the check is the most direct; reference types share code and value types each keep a copy, and the cost lands on the number of runtime types and on value-type code size.

### General Takeaways

1. **Shared code produces the same contradiction**: one body of code, many instantiations — anywhere the runtime needs to distinguish types, it hits this. The three routes are each one answer: compile more code (monomorphization), throw the type information away (erasure), keep the metadata outside the code (the dictionary).
2. **How much you can tell apart depends on the data at hand**: casts can see the arguments because the descriptors exist; catch cannot, because dispatch reads only class metadata. It is not a question of how strong the type system is, but of which piece of data each decision point reads.
3. **The low-level machinery pushes back on the surface syntax**: exception dispatch compares only class metadata, so generic exception types naturally cannot be written into catch; C# can, because the reification route produced real runtime types. A "cannot" at the language layer is often just a "cannot read" at the machinery layer.
4. **Error layering is a general pattern**: errors business code can handle and mismatches in the implementation itself belong to different owners. Every runtime has to draw this line, generics or not.

This framework applies directly to several kinds of judgment: sizing what granularity frameworks like serialization, ORM, and dependency injection can actually distinguish at runtime; deciding whether a language's generics can support reflection needs; and when reading JVM, CLR, or Go runtime code, knowing where to look for type identity. In reverse, before choosing a route you can answer three questions first: how deep the distinctions must go, how much storage and lookup you are willing to pay for that, and on failure whether the program catches it or the virtual machine stops. Its reach has a limit too: it answers what the runtime can tell apart, and does not judge which language's generics are nicer to use.

### NLang Sample Implementation Summary

1. Object casts compare instantiation descriptors; after interning, the same name means the same pointer. When the compiler cannot spell out the canonical name, the type-argument binding record spells it out on the spot.
2. Exception dispatch compares class metadata only; the language layer bans catching by instantiation, and separating instantiations goes through a non-generic base class.
3. Failures come in two layers: a missed cast throws a catchable exception; an invariant violation or exhausted resources halts the process outright.

The decisions in these sections all read the same batch of data: the side table, the frame descriptors, the class metadata records. The storage gained no new category; the execution side only gained a batch of check points. The question asked is not "which piece of code is running" but "who is this object" — the answer rides on the object and the call frame, and the instruction carries nothing but a table index or a type-argument binding record.

In sum, the three scenarios — casts, exception catching, and error layering — all confirm the core point of this post: under a shared-code generics scheme, runtime behavior is not decided by the source text alone, but by which piece of metadata each check point actually reads.

One cost has not been counted: the assembling done on the spot. Every execution spells out the comparison reference once first. Whenever the call site's type arguments can be spelled out in full at compile time, this step could have been finished then: generate the complete descriptor at compile time and write it into the module, and the runtime is left with nothing but a pointer comparison. Getting the compiler to pre-build the instantiation for the runtime is the next thing to solve.

## References

- Java Language Specification §14.20 (try statements: the catch parameter type must be reifiable)
[https://docs.oracle.com/javase/specs/jls/se21/html/jls-14.html#jls-14.20](https://docs.oracle.com/javase/specs/jls/se21/html/jls-14.html#jls-14.20)
- Java Language Specification §8.1.2 (a generic class may not extend Throwable directly or indirectly)
[https://docs.oracle.com/javase/specs/jls/se21/html/jls-8.html#jls-8.1.2](https://docs.oracle.com/javase/specs/jls/se21/html/jls-8.html#jls-8.1.2)
- Oracle Java SE API: Error (serious problems a reasonable application should not try to catch)
[https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/lang/Error.html](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/lang/Error.html)
- Oracle Java SE API: VirtualMachineError (the virtual machine is corrupted or resources are exhausted)
[https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/lang/VirtualMachineError.html](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/lang/VirtualMachineError.html)
- Microsoft Learn: StackOverflowException (unreachable by try/catch since .NET Framework 2.0, and the process is terminated by default)
[https://learn.microsoft.com/en-us/dotnet/api/system.stackoverflowexception](https://learn.microsoft.com/en-us/dotnet/api/system.stackoverflowexception)

[Generic Types in NLang (Part 1): Choosing a Model](https://blog.csdn.net/DLite/article/details/170242246)
[Generic Types in NLang (Part 2): Instantiation Sharing](https://blog.csdn.net/DLite/article/details/170657445)

## Appendix: Glossary

> Note: entries marked **[dictionary route — NLang sample-specific]** describe the current implementation of this post's NLang sample, not an industry-wide standard.

1. **Cast**: treating the value in a slot as another type. Going from a wider type to a narrower one is also called a downcast: only the runtime knows what the value actually is, so it needs a check.
2. **Class metadata**: the runtime entry that describes a class; ordinary classes are registered by fully qualified name, generic classes by the template's unqualified name. A generic template registers exactly one record, shared by all instantiations.
3. **Side table [dictionary route — NLang sample-specific]**: one host-memory table shared by the whole process, laid out cell for cell parallel to the heap's records: if record i on the heap is an object, cell i of the side table stores its instantiation descriptor.
4. **Canonical name**: the standard runtime spelling of an instantiation: the template's unqualified name spliced with the spellings of each type argument, with nesting and arrays folded in recursively. Two instantiations are the same type exactly when their canonical names are the same.
5. **Interning**: the deduplication management for descriptors: before creating one, the process-wide descriptor pool is checked, and a matching name is reused directly. After interning, the same name means the same pointer, and type equality reduces to a pointer comparison.
6. **Descriptor table [dictionary route — NLang sample-specific]**: the data structure that ships with the module as its instantiation-descriptor manifest; entries are canonical names or type-argument binding records, and instructions index into it. Linking merges the identical rows of each module into one.
7. **Conservative scan**: a scanning policy for storage whose content kind is unknown: the bytes are read both as an integer and as a possible object handle, and anything that looks like a live handle is treated as a live object — kept too long rather than collected by mistake. `T` slots use this method, because whether a bare value or a handle sits in the slot depends on the type argument.
8. **Type-argument binding record [dictionary route — NLang sample-specific]**: an assembly instruction carried alongside an instruction, used where the complete name cannot be spelled out at compile time; it records the template name and where each type parameter comes from, and at execution time it spells out the comparison line on the spot against the frame descriptor of the receiver or of the call frame.
9. **Frame descriptor [dictionary route — NLang sample-specific]**: the instantiation descriptor stored in the call-frame record. An instance method carries the receiver's copy; a free function or a static method reads the copy the call site put into the frame.
10. **Type erasure**: an implementation route for generics. The code compiles once, the type arguments are thrown away after compilation, and the runtime cannot tell `List<String>` from `List<Integer>`. Java takes this road.
11. **Reification**: an implementation route for generics. It generates independent runtime type metadata for every instantiation. C# shares code for reference types and generates separate implementations for value types, and in both cases each instantiation has its own runtime type object. The difference from monomorphization is one of emphasis: monomorphization duplicates code, reification produces runtime type metadata; for a generic value-type instantiation the two can happen at once.
12. **Dictionary**: the broad implementation family for generics. Only one copy of the code is kept, and the instantiation's type information lives outside as extra metadata; that metadata can sit beside the object, in the object header, or come in as a hidden call parameter. Go and some custom-built virtual machines follow this family. Beware of two same-word-different-thing traps: first, it has nothing to do with the dictionary container of key-value tables; second, the hidden parameter passed with calls in Go's implementation is also called a "dictionary" — "dictionary" in this post names the implementation route only.
13. **Slot**: the fixed-size cell the virtual machine reserves for each storage location. Scalars go straight into the slot; heap objects go in as handles.
14. **Handle**: a reference value pointing at an object on the heap, playing the role of a garbage-collected pointer.
15. **Boxing**: turning a scalar value into a heap object so it can be stored in a location made for handles.
16. **Unboxing**: restoring a boxed heap object to a bare value placed in a slot, the inverse of boxing.
17. **Exception dispatch**: the matching of a thrown exception against catch clauses: the exception table is looked up by the throw site, and the exception's own class-metadata record is compared against the class-metadata numbers the rows register, along the superclass chain; the first hit takes over.
18. **Reifiable type**: a Java term — a type whose runtime shape can be fully determined. After erasure, a parameterized type with arguments fails the test; which types may be written in a catch is delimited by exactly this line.
19. **Invariant**: a structural condition meant to hold true throughout execution. A violation is not a program error but an implementation defect: the virtual machine reports it and terminates directly, giving user code no chance to catch.
20. **Host [dictionary route — NLang sample-specific]**: the program that embeds and drives the NLang runtime. Host memory here means non-GC-managed memory the sample runtime requests from the system directly, and the side table is stored there.

## Getting and updating

This discussion is based on NLang 0.13.x and may change.

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
