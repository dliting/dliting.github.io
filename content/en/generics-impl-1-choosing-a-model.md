---
slug: generics-impl-1-choosing-a-model
title: "Generic Types in NLang (Part 1): Choosing a Model"
date: 2026-11-07
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170242246
  date: 2026-11-07
translated: 2026-12-24
---

In Java, `List<Integer>` and `List<String>` use one and the same source for `add` and `get`. One body of generic source serving every instantiation (a concrete type such as `List<Integer>` or `List<String>`) is precisely the selling point of generics; how that sharing is implemented on the machine is a question the six mainstream languages answer in four groups: C++ and Rust compile a separate piece of machine code for each instantiation; C# makes `List<int>` and `List<string>` two types; Go and Swift keep the shared code and pass type information through extra hidden parameters at each call site; and Java is the case named in the opening sentence — there is only one body of code, and the type parameter is erased.

The main difference between these generic implementations is not syntax: angle brackets, type parameters, and inference rules all look much alike. The real difference lies in what ends up stored in the machine: whether the code exists in one copy or many, how values of type `T` are stored, and whether the runtime knows what `T` is. These three questions are the skeleton of every generic implementation, and the answers decide not only performance, code size, and the distribution model (the form of artifact in which a library reaches its users), but even what a language can say.

Before landing generics, NLang weighed the same three questions, and what it picked in the end is the dictionary route (dictionary: type information packaged up and passed along with the call — not a dictionary container). This post develops along those three questions: first one pass through each of the four mainstream routes, then a closing section on NLang's own three-stage selection and the language-level rules users see.

## 1. The Three Questions Every Generic Implementation Must Answer

The first question is how many copies of the compiled body there are. When the body of `add` compiles to machine code or bytecode, the compiler must decide whether to emit one copy per instantiation or one copy shared by all instantiations. Emitting a copy per instantiation is monomorphization; of the three sharing routes, type erasure shares most thoroughly, reification (building the concrete type at runtime), as C# does it, shares for reference types and keeps a separate copy per value type, and dictionaries either group sharing by the storage shape of the value — storage traits such as size in bytes and whether the value is a pointer (Go) — or ship one implementation carrying type metadata (Swift).

The second question is how `T`'s values are stored. An `int` is a bare 4-byte value, while a class instance is a handle pointing at a heap object. When a field or a container element is declared with type `T`, the compiler knows neither how many bytes to reserve nor whether the location holds a pointer. The four routes answer differently: monomorphization waits until the instantiation is settled and reserves space by the concrete type; erasure always stores a reference and boxes scalars first (wrapping them into a heap object); reification has the runtime build the layout per instantiation; and the dictionary route carries a type descriptor (the data inside the runtime that describes a type) along, with size and layout both living in the descriptor.

The third question is whether the runtime recognizes `T`. Printing a type name, running a type test, performing a cast, catching and throwing exceptions — all require type information in the runtime's hands. The answers come in three grades: erasure does not even have the identity of the instantiation; monomorphization has the instantiation's identity (C++'s `typeid` and Rust's `TypeId` can only tell whether two types are the same) but cannot produce a type descriptor usable to construct objects or inspect structure; reification and dictionaries carry full runtime type information.

The four routes above are really different answers to the same three questions, and each set of answers is self-consistent. The order in which the questions get answered matters: value representation decides how expensive each route is, the demand for runtime type information further rules out routes that cannot carry type information, and the number of code bodies follows whichever route is chosen.

## 2. Monomorphization: One Copy of the Code per Instantiation

C++ templates are the most typical monomorphizing implementation: at compile time the template is copied once for each concrete type in use, and each copy is compiled independently. Rust follows the same road, and the official tutorial states the mechanism and the payoff plainly: monomorphization means substituting the concrete types in use into generic code at compile time, and using a generic type runs no slower than using a concrete one.

Monomorphization's payoff is thorough performance. The machine code for `Vec<i32>` is written for `i32`: elements sit directly as bare values, with no boxing and no indirection, and the optimizer can inline functions and specialize for the concrete type (rewrite a version of the code just for that type). The C++ claim of zero-cost abstractions has real backing: at runtime there is no generic machinery at all, everything is settled at compile time.

But monomorphization's troubles arrive with "one copy per instantiation" as well. Code size grows with instantiation combinations, and C++ programmers have long had the experience of templates stretching link times and fattening binaries. The distribution problem is more awkward: the side using the library (the consumer, below) must be able to instantiate the template. C++ libraries ship headers; Rust libraries ship rlib artifacts (the distributable files a build produces), which carry, alongside the compiled machine code, compiler-readable metadata so the consumer can instantiate on the spot; an artifact of pure machine code cannot carry template information.

Beyond distribution, the information on the runtime side is equally thin: the runtime holds only the instantiation's identity. C++'s `typeid` and Rust's `TypeId` can tell `Vec<i32>` from `Vec<i64>`, but that identity only tells whether two types are the same — it cannot answer questions about a type's structure, and objects cannot be built from it. The boundary between generics and the C interface (called the C interface boundary below) cannot be crossed either: generic functions cannot be exported to C, because C has no concept of instantiation.

Monomorphization trades code size, compile time, and distribution capability for single-instance performance, and it suits a distribution model in which the consumer takes part in instantiation: headers and rlibs alike require the consumer to hold an instantiable definition.

## 3. Type Erasure: One Body of Code, `T` Wearing a Uniform Coat

Java chose the other extreme: a generic class compiles into one piece of bytecode, and at compile time all type parameters are erased. The Java Language Specification states the rule plainly: the erasure target of a type parameter (called a type variable in the specification) is its type bound (a constraint such as `T extends Number`); when the bound lists several types, the first is taken, and an unbounded `T` erases to `Object`. What the runtime holds is `List`, not `List<String>`; type arguments live only in signature metadata, for the compiler's checking.

Erasure's sharing is total: one body of code, the smallest footprint, bytecode versions mutually compatible, old call code that predates generics spared recompilation, and `List` and `List<String>` one and the same class at runtime. But erasure pays its price in two places.

The first is boxing. Type arguments can only be reference types or wildcards, so an `int` has to put on the `Integer` coat before it can enter a `List`. The cost of boxing comes in two tiers. Inside -128 to 127, the specification guarantees that whenever the boxed value comes from a constant expression, boxing the same value yields the same object, and mainstream JVM implementations such as HotSpot cache the whole range by default; outside the range the specification permits sharing but does not require it, and HotSpot creates a new object on every boxing by default. The one extra dereference on read (following the reference to fetch the value on the heap) is a fixed cost shared by both tiers; whether a new object is created on write is the difference between them.

The second is that the runtime does not know `T`, so the language layer (the rules users see when they write code) has to route around the gap: `new T()` cannot be written, `instanceof List<String>` is illegal, objects carry no type arguments of their own, and reflection can recover type arguments only from the declared signature. This state of affairs has one more name: although every type parameter is erased, some types remain fully usable at runtime, and those types are called reifiable — not the same thing as reification in section 4, and the word will not be used again below.

Erasure's trade-off is clear: sharing and compatibility pushed to the limit, paid for with boxing on hot paths and the absence of runtime type information. The boxing pain has a hidden premise: Java represents value types and reference types differently, a scalar such as `int` does not fit into a location made for object references, and boxing first is the only way in.

## 4. Reification: The Runtime Builds Types per Instantiation

C# walks the middle route: metadata keeps the type parameters, and the runtime constructs the concrete types per instantiation. Microsoft's "Generics in the Runtime" page states the mechanism: each distinct value-type argument gets its own specialized version, so `Stack<int>` and `Stack<long>` are two copies of code; reference types share — the first time one is constructed with any reference type, a specialized version storing object references is generated, and every later reference-type instantiation reuses it, because a reference is always the same size.

Reification's payoff also follows straight from the mechanism: value types need no boxing, and the official documentation says plainly that generic collections storing value types usually perform better because no boxing is needed. The runtime knows `T`: `typeof(List<int>)` is a real type, and reflection, casts, and printing all work normally.

But reification's price is runtime complexity. The runtime has to know how to construct types, cache instantiations, and decide when to use a specialized version and when to share, and that machinery is far bigger than erasure's "throw the types away". Code size lands between monomorphization and erasure: one copy per value type.

The C interface boundary still stops you on the C# route. The dotnet/runtime repository has a discussion titled "Why are generics not supported with PInvoke", and the maintainer for P/Invoke interop (the mechanism by which .NET calls C-style native functions) gives three reasons: P/Invoke was designed to represent C's exported functions, and C has no concept of generics; the mechanism was written for .NET 1.0, before generics existed, and was not extended when generics arrived; and the current mechanism supports only a single IL stub (a short piece of forwarding intermediate-language code). Asked whether there is a technical obstacle, he answered that he cannot think of an obvious one under the current dynamic IL stub system, but the engineering would be substantial, and his personal assessment is that the payoff is small. The hardest of the three reasons lies on the far side of the boundary: C does not recognize `T`, and a generic function has no representation in C to be handed across. The maintainer also gives a workaround: a generic wrapper function that internally calls a P/Invoke declaration with no type arguments.

Full runtime type information and runtime complexity are two faces of one thing here.

## 5. Dictionaries: One Body of Code, Type Information Passed as an Argument

Go 1.18's generics are the dictionary route fully implemented, and the implementation design document takes the mechanism down to engineering detail: every call to a generic function carries a hidden parameter called a dictionary, holding the type arguments' runtime type descriptors, types derived from them (such as `*T` and `[]T`), interface method tables (used to find a method implementation when calling through an interface), and the rest. A generic function is never "compiled once for all type arguments"; the sharing boundary is drawn at groups.

The grouping rule is necessary and sufficient: types that are all pointers form one group, and non-pointer types are grouped one by one by underlying type (the type left over after stripping type aliases). Go calls this grouping gcshape: all pointer types share one shape and are named by the same shape type, with `*uint8` standing for the group; slices, maps, and strings each have their own underlying type and form their own groups.

The grouping is drawn finely as well: `int` and `float64` are in different groups, because integer and floating-point arithmetic differ anyway; `int16` and `int32` are also in different groups, because Go's shift rules differ by integer type and sharing one implementation would change the semantics. The fine drawing has one more purpose: it keeps built-in operators outside the dictionary — the implementation of `+` for a given type is fixed into the shape's instantiation at compile time, so the dictionary never needs to carry it.

Swift walks a similar road with a different center of gravity: generic code keeps one general implementation, type parameter information is passed at the call, and a value whose layout is unknown is passed as a memory address rather than by value itself; metadata records are created on demand by the runtime, and the ABI (the binary-level convention for how arguments are passed and values are represented across a language boundary) promises every type a unique metadata record, with two metadata pointers comparing equal exactly when the two types are equal. Whether two types are equal therefore reduces to a single pointer comparison, with no field-by-field comparison left.

For the demand that wants both one body of code and a runtime that knows `T`, the dictionary satisfies both at once: one body of code, shared up to the shape boundary; a runtime that knows `T`, because the dictionary carries the type information along. The number of copies therefore converges on shape combinations instead of exploding across type combinations. The price is indirection and convention: generic operations on `T` reach the type information through the dictionary before dispatching (finding and invoking the method to run); the calling convention changes with it, and every call crossing a generic context carries the hidden parameter — a non-generic function calling a generic function is no exception. The exclusion of built-in operators from the dictionary noted above is one place where this indirect cost is clawed back.

Shape grouping carries one more cost: the finer the shapes are drawn, the more the instantiation count grows with shape combinations. The saving grace is that shape combinations are decided by the merged shapes: the type arguments in use are coalesced into shapes first, with all pointer-like arguments folding into the same shape, so the combination space is far smaller than that of the type arguments themselves.

## 6. The Four Routes Side by Side

| Dimension | Monomorphization | Erasure | Reification | Dictionary |
| --- | --- | --- | --- | --- |
| Code body | one per instantiation | one | per value type, shared for reference types | Go one per shape, Swift one with metadata |
| Representation of `T` values | bare value | boxed reference | bare for value types, shared for references | Go representation per shape, Swift layout per metadata |
| Runtime knows `T` | instantiation identity only | no | yes | yes |
| Boxing | none | every scalar boxed | value types not boxed | none |
| Code size | grows with combinations | smallest | medium | small (Go grows with shape combinations) |
| Binary distribution | must carry instantiable template info | bytecode suffices | metadata suffices | must carry template and dictionary info (Go) |
| C interface boundary | cannot export | `T` invisible | P/Invoke forbids | hidden parameter cannot cross C |
| Representatives | Rust, C++ | Java | C#/.NET | Go 1.18, Swift |

The comparison table is only raw material; the judgment has to be made separately. The real question is not "which route is best" but "given this language's value representation, distribution model, and runtime type information needs, which routes are open to it"; once the requirements get specific, the routes that stay open may shrink to one.

## 7. What the Choice Really Depends On

The first decisive premise is value representation. In a language with a uniform value representation — every value occupies a storage location of the same size and heap objects always live as handles — the erasure and dictionary routes pay nothing extra for two value representations; in a language where `int` and objects are represented differently, erasure necessarily boxes, and monomorphization and reification come out natural instead. Java's boxing pain is not erasure's design mistake; it is a debt carried by the value representation.

The second decisive premise is the demand for runtime type information, which sets the lower bound on the type information the runtime must carry. If a language needs generic instantiations in exception catching, type tests, or serialization, what it needs is complete type information usable for dispatch and construction: pure erasure lacks even the instantiation's identity and is ruled out on the spot; pure monomorphization has only the identity and cannot answer questions about a type's structure. Conversely, when that information is not needed, erasure's simplicity is hard to refuse.

Beyond the premises stand two hard constraints. The first hides in the distribution model: it is easy to underestimate, but no less binding for that. Once the form of distribution is settled it is very hard to reverse — what the consumer ends up holding is decided by it, and it in turn pins the selection. Monomorphization requires the consumer to hold the template, and a language that distributes compiled artifacts never gets an instantiable template: JVM bytecode, .NET metadata, and NLang's current `.ncu` are all in this form, so monomorphization was never a candidate.

The second hard constraint is the C interface boundary that all four routes face; they differ only in how they face it: monomorphization cannot export, erasure cannot see it, reification forbids it outright, and the dictionary's hidden parameter cannot cross C either. Crossing the boundary takes roughly two kinds of approach: either never let `T` across — precisely the wrapping idea the C# maintainer suggested, with whole batches of wrapper functions handed to a code generator at volume — or turn the type information into a data structure both sides can read and pass that across.

## 8. Where NLang Lands: A Three-Stage Selection

NLang's current runtime is a bytecode virtual machine: every variable's value sits in a fixed 8-byte storage slot, scalars go straight into the slot, heap objects go in as handles; the artifact is the compiled `.ncu`; and the host (the program that embeds and drives NLang) is C++, with a native function registration mechanism. These facts predate the selection and set the range of what is selectable.

The selection started from "the two forms are mutually exclusive": a generic class either binds its template to the host with all methods implemented in C++, or compiles the template with all methods going through bytecode, no mixing. That road was rejected quickly, because from the user's side the interface is awkward: the fact that one method in a class needs binding to the host does not mean the rest do.

Rejected next was per-instantiation monomorphization, for three reasons: code volume inflates with instantiation combinations; across compilation units (library and user code compiled separately) the consumer must recompile the template code; and it runs against the existing architecture. Checking the code showed further that NLang's instantiations already share one template name carrying neither type arguments nor a package prefix: a generic class's class-metadata entry is registered by its unqualified name (the template name without a package prefix, such as `Box`), while ordinary classes use the fully qualified name (the full name with the package prefix, such as `a.Box`). A generic class template occupies exactly one entry in the runtime's class metadata (the runtime entry that describes a class, equivalent to the JVM's Klass or .NET's MethodTable), a generic interface one interface record, and a generic free function (a top-level function with type parameters) one function record in the function table. Instance-method dispatch already goes dynamically by name through the receiver object. The status quo, then, is not per-instantiation code duplication: introducing monomorphization would be introducing a new mechanism, not preserving an old one.

What was adopted last is the dictionary model: each generic template yields exactly one record of its kind (generic classes a class-metadata entry, generic interfaces an interface record, generic free functions a function record), method bodies and function bodies are each compiled exactly once against the type parameters, and the type parameters in signatures and fields keep their parameterized form (the signature still reads `T`); instantiation happens at the compiler's resolution stage as signature substitution (replacing the `T`s in a signature with type arguments), for type checking to use. On the runtime side, by the current design, type information is carried by an instantiation descriptor: the descriptor records the type argument's name, the kind it resolves to (class, array, scalar, and so on), and its nested structure.

In the current implementation there are two places the runtime keeps the descriptor at hand: a generic instance object occupies one cell in a side table maintained alongside the heap (in host memory), holding its own descriptor — its role is what the class pointer in the JVM object header or the method table pointer in the .NET object header does, except collected into an off-heap table indexed by object number; a call with no receiver has the call site deliver the descriptor into the callee's call frame. A call frame is the record a call owns alone, holding arguments, local variables, and the return location. The division of labor over where type information lives is covered in *Generic Types in NLang (Part 2): Instantiation Sharing*.

Three architectural facts hold the dictionary route up; in NLang it walks with the existing architecture rather than against it. The first fact is the slot: a uniform 8-byte slot means a `T` field occupies exactly one slot for any type argument, a `T[]` field is one handle, and one template layout holds for every instantiation.

The second fact is dispatch: methods dispatch dynamically by name through the receiver object, so member calls on `T` need no new mechanism.

The third fact is the artifact: the `.ncu` artifact already serializes class metadata and function bytecode, and distribution across compilation units is "one record plus one body of bytecode", sparing the consumer recompilation — exactly what monomorphization cannot give.

What remains is the C interface boundary, which the descriptor answers. By the current design, the host interface ABI gains two callbacks, `typeArgCount` and `typeArgName`, which carry type-argument descriptors at call time; once wired in, the host can ask "what is `T` this time" when a native method is called. C# never let generics cross P/Invoke, and the maintainer's personal judgment was that the payoff cannot support the engineering; the difficulty was always the missing representation of `T` on the far side, and NLang describing `T` as a data structure supplies exactly that representation, which is what makes this boundary discussable at all (the C interface boundary itself is detailed in [Implementing a Concurrent Language (Part 7): Concurrency and Native Calls](https://blog.csdn.net/DLite/article/details/170124784)).

## 9. The Language Layer: What Users See

Once the selection is folded into the language layer, users need remember only a few rules.

```
import io;

class Box<T> {
    public T value;
    public Box(T v) { this.value = v; }
    public T get() { return this.value; }
}

class Pair<K, V> {
    public K key;
    public V value;
    public Pair(K k, V v) { this.key = k; this.value = v; }
}

class Node<T> {
    public T value;
    public Node<T> next;
    public Node(T v) { this.value = v; }
}

int main() {
    Box<int> b = Box(7);
    Box<string> s = Box("hello");
    Pair<string, int> p = Pair("answer", b.get());
    Node<int> head = Node(1);
    head.next = Node(2);
    List<Array<int>> grid = {};
    grid.add([1, 2]);
    grid.add([3, 4]);
    io.print("box: " + b.get() + " / " + s.get());
    io.print("pair: " + p.key + " = " + p.value);
    io.print("chain: " + head.value + " -> " + head.next.value);
    io.print("grid[1][0]: " + grid[1][0]);
    return 0;
}
```

Actual output:

```
box: 7 / hello
pair: answer = 7
chain: 1 -> 2
grid[1][0]: 3
```

The language-layer rules are four; the first two come straight from the selection above, the third draws the boundary of the instantiation mechanism, and the fourth comes from the existing design of array types. First, construction writes only the type name with no angle brackets, and the instantiation is read from the declared type, so in the line `Box<int> b = Box(7);` the angle brackets appear exactly once. Second, each instantiation is an incompatible type and method checking runs against the substituted signature: in the example `grid`'s element type is `Array<int>`, its `add` accepts only that element type, and `grid.add("wrong")` is a compile error. Third, a generic class may refer to itself — `Node<T>`'s `next` field is a `Node<T>`; but a field type that nests a new instantiation over itself, such as `A<A<T>>`, is rejected. Other nesting spellings are allowed, the self-nesting chain expands to at most 16 levels, and nestings whose arguments are all known are exempt from that limit. Fourth, `List<Array<int>>` and `List<int[]>` are two spellings of the same type, and elements fetched keep their array type.

In the current design, every instantiation of the built-in containers `List` and `Dict` shares one runtime class, and elements share exactly one representation: always a handle pointing at a heap object. Scalars, `string`, and enums are boxed on insertion. What decides storage by reference is not the slot's size but the element access logic the built-in containers share: that logic must treat every element as a reference, and comparing by content means following the handle out to the value on the heap, so under that logic the handle is the only representation that holds for every type argument. A user generic class's `T` field is different: accessing it just moves 8 bytes into or out of the slot without reading the content; what sits in the slot follows the type argument, and a scalar goes straight in.

Storage by reference is about storage, not value semantics. A scalar comes back as an unboxed copy, and changing the copy does not touch the container; a class element comes back as the same handle, and a change goes to the shared object. The comparisons in `indexOf` and `contains` split along the same line: boxed values compare by content, classes and arrays by handle identity. Boxing does not share equal values and has no small-integer cache like Java's; every boxing creates a fresh object on the heap, costing more space than the bare value, and for a bulk `List<int>` the allocation pressure is this design's real cost.

Arrays, as a special kind of container, take another road: an `int[]` stores its elements compactly at their element width, unboxed.

## Closing

The four routes above come down, at root, to four answers to the same three questions, and the choice among them is decided by the language's value representation, distribution model, and runtime type information needs — syntax is only the wrapping of the answer. As for the hard constraint of the C interface boundary, it is a limit all four routes share, and it does not change what the choice comes to.

Route by route: a language whose consumer takes part in instantiation and does not require runtime type information suits monomorphization; a language whose values all occupy same-sized storage locations and which needs no runtime `T` suits erasure. The reification route has to be fed by a heavyweight runtime, and not every language can afford it. As for the demand that wants the code body fixed at compile time with no runtime-generated specializations while still carrying `T` into the runtime, the dictionary is so far the only route anyone has made work, and the indirect cost is its price.

NLang's answer follows its own shape: the uniform slot lets one layout serve every instantiation, name-based dispatch removes the need for a new mechanism for calls on `T`, the binary artifact makes template-plus-descriptor necessary, and the native host gives the descriptor something to do.

This post is Part 1 of the "Generic Types in NLang" series.

## References

- The Rust Programming Language 10-1: Generic Data Types https://doc.rust-lang.org/book/ch10-01-syntax.html
- Java Language Specification §4.5, §4.6, §4.7 https://docs.oracle.com/javase/specs/jls/se21/html/jls-4.html
- Java Language Specification §5.1.7 (boxing conversion) https://docs.oracle.com/javase/specs/jls/se21/html/jls-5.html
- Swift ABI: Type Metadata https://github.com/apple/swift/blob/main/docs/ABI/TypeMetadata.rst
- Swift ABI: Calling Convention https://github.com/apple/swift/blob/main/docs/ABI/CallingConvention.rst
- Go 1.18 Implementation of Generics via Dictionaries and Gcshape Stenciling https://github.com/golang/proposal/blob/master/design/generics-implementation-dictionaries-go1.18.md
- Microsoft docs: Generics in the Runtime https://learn.microsoft.com/en-us/dotnet/csharp/programming-guide/generics/generics-in-the-run-time
- Microsoft docs: Introduction to Generics https://learn.microsoft.com/en-us/dotnet/standard/generics/
- dotnet/runtime discussion: Why are generics not supported with PInvoke https://github.com/dotnet/runtime/discussions/46204
- [Implementing a Concurrent Language (Part 7): Concurrency and Native Calls](https://blog.csdn.net/DLite/article/details/170124784)

## Appendix: Glossary

If you run into an unfamiliar term, check here first; skipping it does not affect the main line.

1. **Monomorphization**: at compile time, generating an independent copy of generic code for each concrete type in use.
2. **Type erasure**: erasing the type parameters at compile time so generic code compiles into one body of code, replacing `T` with its bound type, and an unbounded `T` with `Object`.
3. **Reification**: constructing concrete types at runtime per instantiation, with type arguments available at runtime.
4. **Dictionary**: hidden data passed along with a call's parameters, carrying type information such as the type arguments' type descriptors, derived types, and method tables.
5. **Instantiation**: the process of filling type arguments into a generic definition to get a concrete type; this post also uses the word for the resulting concrete type — `List<int>`, for example, obtained by filling `int` into `List<T>`.
6. **Type descriptor**: structured data that identifies a type at runtime. In Go's dictionaries it means the runtime type descriptor of a concrete type (a `runtime._type` pointer); NLang's instantiation descriptor additionally records the type argument's name, kind, and nesting structure.
7. **Side table**: an auxiliary table maintained cell by cell alongside the heap: the i-th object on the heap stores its type descriptor in cell i of the table, and an array stores its element type descriptor. The table lives in host memory, outside the garbage collector's scan; keeping the descriptor stored here rather than in a slot on the object itself avoids disturbing the field offsets compiled into the bytecode.
8. **Class metadata**: the runtime entry that describes a class, holding its name, methods, and static area. Ordinary classes are registered by fully qualified name; generic classes by the template's unqualified name, one entry per generic template, shared by all instantiations. Equivalent to the JVM's Klass or .NET's MethodTable.
9. **Boxing**: converting a scalar value into a heap object so it can be stored in a location made for references.
10. **Unboxing**: restoring a boxed heap object to its original value, the inverse of boxing.
11. **Slot**: a fixed-size storage unit the virtual machine reserves for each variable location. In NLang's current runtime every slot is fixed at 8 bytes; scalars go straight into the slot and heap objects go in as handles.
12. **Handle**: a reference value pointing at an object on the heap, functioning as a garbage-collected pointer.
13. **Artifact**: a distributable file produced by the build or delivered with a library — C++ headers, Rust rlibs, NLang's `.ncu`.
14. **Consumer**: the side that uses a library, as opposed to the side that provides it.
15. **Distribution and dispatch**: these two words mean different things in this post. Distribution is what form of artifact a library hands to its users — headers, rlibs, bytecode artifacts; dispatch is how a single call finds the method to execute.
16. **Language layer**: the rules users see when they write code, as opposed to how things are implemented on the machine.
17. **gcshape**: Go's instantiation-sharing grouping: types that are all pointers, or that share an underlying type, form one group, and all types in a group share one instantiation of the code.
18. **Stub**: a short piece of code that automatically forwards a call to the real implementation; the IL stub mentioned in the text is the intermediate-language code .NET generates for P/Invoke native calls.
19. **P/Invoke**: the mechanism by which .NET calls C-style native functions.
20. **Host**: a program that embeds and drives another language's runtime; here, the C++ program that embeds NLang.
21. **Frame (call frame)**: a small record the runtime opens for each call, holding arguments, local variables, and the return location.
22. **ABI (application binary interface)**: the binary-level convention for how arguments are passed and values are represented across a language boundary.
23. **Unqualified name and fully qualified name**: an unqualified name is a type name with no package prefix, such as `Box`; a fully qualified name carries the prefix and is the complete name, such as `a.Box`. Generic class templates register their class metadata by unqualified name; ordinary classes by fully qualified name.

## Getting and updating

This discussion is based on NLang 0.13.x and may change.

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
