---
slug: generics-impl-2-instantiation-sharing
title: "Generic Types in NLang (Part 2): Instantiation Sharing"
date: 2026-11-12
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170657445
  date: 2026-11-12
translated: 2026-12-24
---

The same pair of angle brackets can mean two entirely different things once it reaches the machine. Java's `List<String>` and `List<Integer>` run the same bytecode; C++'s `std::vector<int>` and `std::vector<std::string>` compile to two copies of machine code.

There are three common ways to take generics down to the machine:

* **Compile each instantiation separately.** An instantiation is the concrete type you get by filling a generic template with type arguments, such as `Box<int>`. `Box<int>` and `Box<string>` each get their own dedicated machine code: the compiler expands the template into concrete code per argument set. C++ and Rust take this route, called monomorphization.

* **Compile one copy and throw away all type information.** After compilation `T` is gone, and the runtime only knows "there is an object here". Java takes this route, called type erasure. There is only one copy of the code; the price is that at runtime you cannot tell `List<String>` from `List<Integer>`.

* **Compile one copy and keep the type information as data.** The code is shared, and each instantiation additionally has a queryable record that lets the runtime answer "which type is this". This route is called the dictionary, and it is the one NLang chose ([Generic Types in NLang (Part 1): Choosing a Model](https://blog.csdn.net/DLite/article/details/170242246)). The word crops up once more later: Go's implementation delivers type information along with each call, and that hidden parameter is also called a "dictionary". In this post "dictionary" refers to the route alone; when that parameter comes up it gets named separately.

Beyond these three there is a fourth: reification, where the runtime materializes concrete types per instantiation during execution. C# shares code for reference types and keeps a separate copy for each value type; the full four-way comparison is in *Generic Types in NLang (Part 1): Choosing a Model*. This post compares only three because reification is two-faced: sometimes it looks like monomorphization (a private copy per value type), sometimes like the dictionary (type information carried along); when the trade-offs are weighed, it lands inside the same space those three represent.

First, a minimal example that the following sections all use as a specimen:

```
class Box<T> {
    public T value;
    public Box(T v) { this.value = v; }
    public string tag() { return typeName(T); }
}
```

The body of `tag` contains exactly one expression, `typeName(T)`: call it through `Box<int>` and you get "int"; call it through `Box<string>` and you get "string". There is only one method body, and neither answer was pre-written into the code — the runtime reads it out of somewhere. Most of the sections below revolve around this `Box`; the full example in section 3 adds two more methods to it.

The four routes differ not at root in how many copies of the code they compile, but in who keeps the answer to "who is `T`": monomorphization has the compiler bake the answer into the generated code, type erasure simply discards the answer, and the dictionary stores the answer as data the runtime can look up.

That is also the essence of sharing: once the generic code is collapsed into one copy, the answer to what `T` is needs a home outside the code.

So to size up any language's generics implementation, three questions estimate its price: how type identity is represented, where it is stored, and when it is written in. The three questions map to the three dimensions of representation, storage location, and timing; once all three answers are in, the cost is clear.

NLang serves as the specimen below. It puts these decisions in the open: how class records are registered, what a descriptor looks like, when it is written into an object — each has a counterpart in the code, no guessing required. The conclusions are not limited to this language: any generics implementation that chooses to keep type information at runtime answers the same questions; only the answers differ.

For it to read out the right answer, three things must be settled first:

* How `T`'s identity is represented. On what grounds two instantiations count as the same type, and on what grounds they count as different.

* Where that identity is stored. An object carries no type arguments of its own, so where in or beside the object does it live.

* When it is written in. At the moment of construction, how much the compiler can compute and how much the runtime must fill in.

Settle the three, and `typeName` just reads along them; leave them unsettled, and printing a type name or counting per instantiation is out of the question.

Sharing carries one more cost: a generic class cannot have static fields, and each instantiation's own state must be made up by the user. Where that cost comes from and how to make it up gets spelled out later.

Every term is explained where it first appears, and a summary table at the end of the post is there to check whenever a word blocks you.

## 1. Runtime registration: one record per template

In Java, `ArrayList<String>` and `ArrayList<Integer>` are the same class at runtime, and `getClass()` compares them as exactly equal. Yet the value returned by `get(0)` can be used directly as a `String` with no explicit cast, because the compiler inserts a `checkcast String` after the `get` call: the runtime `get` returns only an `Object`; the conversion is the compiler's job. The type arguments are used up during compilation and discarded — not one bit is left at runtime. The conversion did not disappear; it just moved from your hands to the compiler's.

Whether generic code is shared is easiest to judge from the runtime's registry: what got registered, and what did not.

A class record is the entry the runtime creates for each class — name, methods, static area — and method dispatch finds its target through it (class metadata, the counterpart of the JVM's Klass or .NET's MethodTable).

In NLang's runtime a generic template registers exactly one record: a generic class registers a class record under the template's unqualified name `Box`, without `<T>`; a generic interface likewise registers one interface record; a generic free function registers one function record, kept in the function table. Method bodies, interfaces' static method bodies, and free function bodies are therefore all compiled once.

`Box<int>` and `Box<string>` are two distinct types at compile time, but neither registers itself with the runtime. As types being checked, they take shape only at compile time: type checking substitutes the arguments for the `T` in the signatures, and once checking is done the two instantiations share that one piece of bytecode.

So when `Box<int>` calls `tag` from the opening example, how does the call land on that shared method body? Through method dispatch: on `b.tag()`, the runtime first finds which class the object `b` belongs to, then looks up the method named `tag` in that class's record and jumps to it. No "`tag` specialized for int" is needed — dispatch lands on the one and only method body on its own. Free functions need none of this dispatch: the call binds to that function record at compile time, and the instantiation difference is just one descriptor line attached at the call site.

Slot arithmetic inside the method body is the same for every instantiation too. Each field of an object occupies one storage cell, called a slot here; a slot is a fixed 8 bytes, exactly the width of a machine word on a 64-bit machine. A `T` field takes one slot, and that layout holds for any argument.

Note that what is shared is code, not state. Every `Box` object has its own field slots: `Box<int>` stores its int, `Box<string>` stores its handle (a reference to the string object on the heap), and they have nothing to do with each other. The static area, on the other hand, belongs to no single object — a class shares one. In a sharing model, one implementation means one static area, and all instantiations share that same block.

The `T` field causes no trouble for the layout, but it brings trouble to the garbage collector.

The garbage collector periodically scans the objects on the heap, following fields to find which live objects are still referenced. On ordinary fields it is confident: the type tells it whether the cell holds an integer or a handle. On a `T` slot it stalls: the same 8 bytes is an integer when filled with `int` and a handle when filled with `string`, and the slot alone cannot tell the two apart.

Reverse-lookup by type is possible here: the descriptor described in the next section records the kind of each type argument — look it up, and if it is a scalar skip it, if it is a handle chase it; the collection stays precise and leaves no extra garbage behind. But that path has a precondition: every `T` slot needs one or two extra table lookups, and every lookup must succeed — the collector sweeps more than object fields; positions like local variables in call frames are in scope too. Anywhere the lookup fails, a live object may be let go, and that error is unacceptable. Conservative scanning does not depend on such records: it reads the 8 bytes once as an integer and once as a possible handle, keeping both interpretations; if either interpretation looks like a handle to a live object, it is treated as one — better to keep an object too long than to collect one wrongly. The price is that a few objects that should have been freed linger now and then, and memory grows a little. This is the price a shared representation pays.

## 2. Identity and equality: canonical name plus interning

Since instantiations are not registered at runtime, `T` has to be brought back as data. Whatever comes back must answer two questions: what is this instantiation called, and are two instantiations the same one. In this post "package", "module", and "compilation unit" are not distinguished — all mean a code unit that compiles and imports independently.

NLang's approach gives each instantiation a descriptor — a small piece of data that records "which type I am". A canonical name then gives it a globally unique name (the same problem C++'s mangled name and .NET's assembly-qualified name solve), and whether two instantiations are the same is decided by comparing that name. The spelling rule: the template name is written fully qualified, while types in the root package use the unqualified name; behind it comes the spelling of each type argument, with nested instantiations and arrays spelled in recursively. An array of `Box<int>`, for example, is written `Box<int>[]`. Among arguments, builtin types use the unqualified name; user types (classes, interfaces, structs, enums) declared in some package carry the package name, written `package.Type`. When an argument is itself an instantiation, the same rule recurses, and its template name likewise goes fully qualified.

Besides its spelling, an argument also carries two things: a kind byte marking whether it is an integer, a string, or a class; and an accompanying payload holding the concrete details for that kind, such as an integer's width or a struct's qualified name. A scalar's width is recorded directly in the kind, so `long` and `int` are two different kinds and never get mixed up. A struct carries its qualified name; a class carries its class record. When `T`-operations come up later, kind dispatch reads exactly this payload — nothing has to be reverse-parsed from the spelling string.

For one spelling, the whole process keeps exactly one descriptor object: before creating one, the process-wide descriptor pool is consulted, and a descriptor with the same spelling is reused directly. This step is interning. After interning, "are these two instantiations the same?" collapses to a single pointer comparison — no field-by-field checking.

Swift makes the same promise in its type-metadata specification: every type has a unique metadata record, and two metadata pointers are equal if and only if the two types are equivalent ([Swift ABI: Type Metadata](https://github.com/apple/swift/blob/main/docs/ABI/TypeMetadata.rst); ABI here means Application Binary Interface). What it relies on is that a given type ever generates one copy of metadata, and whoever needs it gets the same copy.

NLang's interning uses the same trick, except that where Swift puts that pointer in the object header, NLang puts it in a side table. A side table is an auxiliary table the runtime maintains alongside the heap, one cell per heap record.

One thing has to be spelled out about cross-module cases: the template name in a generic spelling is fully qualified, and only types in the root package use the unqualified name. `Box` in package a and `Box` in package b, both filled with `<int>`, spell to two different strings and count as two separate instantiations. There is a direct reason for this: the compensation pattern in section 5 keys on `typeName(T)`; with a `Sensor<int>` in each of two packages, unqualified names would merge the two types into one key and the counts would bleed together. Fully qualifying the template name keeps same-named cross-package templates apart by construction.

The same `Box<int>` also shows up in two compilation units, each recording a line for it in its own module-level descriptor table (the data structure that stores the list of instantiations with the module); for the same instantiation the spellings are naturally identical, so the step that stitches several artifacts into one program (linking) merges the two lines into one. In the end the process keeps exactly one effective record across all the modules' descriptor tables.

Descriptors travel with objects. The runtime's heap itself is a row of slots; each heap slot holds an object or an array record, and the heap index is its number. The runtime separately maintains a side table alongside the heap.

The side table is not one per object but a single table shared process-wide; it too is a row of slots, always as long as the heap's row: as many records, as many cells, regardless of how many fields any one object has. If the heap's i-th slot holds the i-th record, the side table's i-th cell stores that record's instantiation descriptor. When a construction instruction executes, the interned descriptor pointer is written into the side-table cell that corresponds to the object's heap index.

The same side table doubles as the registry for array element types: when the elements are instantiation objects, that cell stores the element type's descriptor, and it is what tells `Box<int>[]` from `Box<string>[]` at cast time.

Put two objects in, and it looks like this:

| Object | The object's own slot | Its cell in the side table |
| --- | --- | --- |
| `Box<int>` #1 | one slot: `7` | pointer → `"Box<int>"` |
| `Box<string>` #2 | one slot: a handle to `"hi"` | pointer → `"Box<string>"` |

The two pointers point to entries in the descriptor pool — the very pool interning consults, and the process has only this one.

A heap slot being reused is no problem. After a record is collected, its slot is handed to a new record; for every object and array that needs a descriptor, the runtime rewrites the corresponding side-table cell at allocation time according to the new type: a descriptor if there is one, null otherwise, so a reused cell never keeps the previous occupant's descriptor. The side table itself lives in host memory. The host is the program that embeds and drives the NLang runtime, and host memory is the part the runtime requests directly from the system, outside the garbage collector — so the side table is outside the scan's reach.

Why not just put the descriptor pointer in one of the object's own field slots? Because the field-access instructions in the bytecode hard-code the byte offset from the start of the object. Add one extra field slot to the object layout and generic objects and plain classes need separate field offsets, with every such instruction following suit. The side table occupies its own row of slots outside the object, its length following the heap, and the object's own layout does not move at all.

## 3. Write timing: the moment of construction

The descriptor is written into the object when the construction instruction executes. Whether it must be computed on the spot depends on whether the type arguments are fully known at compile time.

Fully known arguments are the simplest case. In `Box<int> b = Box(7);` the argument is obvious at a glance (NLang constructs an object by writing the type name followed by parentheses — no `new` needed); the construction instruction carries an index into the descriptor table, and the table holds the whole spelling. The spelling is interned when the module loads, and execution just attaches it.

The hard case is constructing an object with `T` inside a shared method body. `Hold<T>`'s body contains `Box<T> wrapped = Box(payload);`, where `payload` is `Hold`'s own `T` field; that body is shared by every instantiation, so at compile time the construction site cannot know what `T` will be filled with, and the spellings cannot be enumerated in advance.

The type arguments of a call need somewhere to live, and that place is the frame. Each function call gets a small record block from the runtime — parameters, locals, and the return position — called a frame. Each frame also has a field recording the type arguments involved in the call, called the frame descriptor; for an instance method, the frame descriptor is simply the one on the receiver.

With the frame descriptor available, such construction sites can carry a type-argument binding record — assembly instructions saying which pieces are missing and how the runtime fills them: the template name, plus the source of each type argument. There are only two ways to write a source: "take the i-th argument of the frame descriptor" or "a constant spelling". Array elements and nested instantiations wrap one more layer of source description around the outside.

At execution the arguments are assembled per the binding record, interned into a descriptor, and written into the object.

The example below is still the `Box` from the opening code block, with two methods added — `selfName` and `staticTag` — and a new class `Hold` built on top; `Hold`'s `label` method walks exactly the process just described: the construction happens inside a method body shared by all instantiations, and the spelling takes shape only at runtime.

```
import io;

class Box<T> {
    public T value;
    public Box(T v) { this.value = v; }
    public string tag() { return typeName(T); }
    public string selfName() { return typeName(Box<T>); }
    public static string staticTag() { return typeName(T); }
}

class Hold<T> {
    public T payload;
    public Hold(T v) { this.payload = v; }
    public string label() {
        Box<T> wrapped = Box(payload);
        return wrapped.selfName() + ": " + wrapped.tag();
    }
}

int main() {
    Hold<int> hi = Hold(7);
    Hold<string> hs = Hold("hello");
    io.print(hi.label());
    io.print(hs.label());
    io.print(Box<int>.staticTag());
    io.print(Box<string>.staticTag());
    return 0;
}
```

Actual output:

```
Box<int>: int
Box<string>: string
int
string
```

The first two lines come from the two `label()` calls, the last two from the two `staticTag()` calls. `Box<int>: int` is the instantiation's full name spelled out by `selfName()`, followed by the argument spelling read out by `tag()`.

Constructing inside a method body is the hardest spot in the dictionary model: a single shared method body can still create new generic objects, and such an object's identity is fixed only at runtime. Neither monomorphization nor type erasure has this problem — the former nails the construction site's type to the arguments at compile time, the latter has no instantiation identity to speak of at all. What the dictionary model must answer is how to turn something uncomputable at compile time into data the runtime can look up. The type-argument binding record is the answer: where the construction site cannot spell out the type arguments at compile time, it does not force a spelling — it encodes the spelling recipe itself as data carried along with the instruction, and at execution the arguments are assembled per the recipe, the real descriptor is built and attached to the new object.

## 4. Reading T back: typeName and kind dispatch

Identity answered only one question: whether two instantiations count as the same. One step further is the question of whether the type itself can be taken out and used as data.

In C#, `typeof(List<int>)` yields the concrete type; in Java `List<String>.class` cannot even be written. The difference is whether the runtime can recognize a concrete instantiation type.

With descriptors, more is possible than checking whether two instantiations are equal: the descriptor carries the name, and the name itself can be read out and used as a string. That is `typeName`: it takes a type expression as its argument and returns the type's canonical spelling as a string.

A concrete type is settled at compile time. `typeName(Box<int>)` compiles straight to a string constant, and nested and array shapes fold away the same way.

When `T` appears alone, not wrapped in any other type, that shape is a bare `T`. It compiles to "read the corresponding argument's spelling from the frame descriptor". In an instance method's frame that is the descriptor on the receiver; in a method body or function body with no receiver, the read takes the one the call site passed into the frame — the same mechanism either way.

When `T` sits inside another type, such as `Box<T>` or `T[]`, the whole spelling cannot be fetched in one piece, and it compiles to segment-by-segment concatenation at runtime: the instruction carries a line of the descriptor table, the line holds assembly instructions spelling out which segments are fixed at compile time (the template name and the already-known arguments — the constant segments) and which segment waits for `T` (the `T` segment, tagged with which argument of the frame descriptor to take). At execution the `T` segment is read from the frame descriptor and slotted, in order, between the constant segments, and the complete spelling is returned. The two lines that printed `Box<int>: int` and `Box<string>: string` in the earlier example came from exactly this.

Equality, concatenation, printing, reading a type name, and casting on `T` are another face of the same thing. The opcode is the part of a bytecode instruction that says what the instruction does — effectively the instruction word. These operations dispatch on the kind recorded in the descriptor. Why does equality need the kind? Because on different types, "equal" simply means different things:

* For equality: scalars compare by value at their own width, strings compare by content, structs compare field by field — recursing into a field that is itself a struct — function values compare by record contents, and class instances and arrays compare by handle identity.

* Comparing `T` to `null` follows the kind as well: for the scalar kinds the comparison is always false, the handle kinds compare against 0.

These operations add no new semantics for generics; they replay, per type argument, the rules each type already has: how scalars compare equal, how strings compare equal, how class instances compare equal — each returns to its own answer. The descriptor is the dispatch table for that replay.

The capabilities NLang implements today have a boundary. What `T` supports for now: equality, concatenation (writing `+` between a `T` value and a `string` — concatenating `Box`'s `value` field is written `value + "!"`), printing (outputting the `T` value itself), reading a type name, and the `x as T` cast.

Two things cannot be written yet. One: a fixed-length array of `T`, such as `T buf[3];` — rejected outright at compile time, with a clear diagnostic. Two: making `T` satisfy a requirement such as `<` comparison — there is no syntax to express it yet.

The set of operations available on `T` does not grow or shrink with the argument; what varies with the argument is the behavior inside each operation, each following the existing rules of its kind.

The runtime decision when casting an object to a concrete instantiation, and how an exception handler catches a generic type, rest on this same identity; both belong to runtime type checking, which this post does not cover.

## 5. The gap in sharing: each instance's own state

Everything so far is the code half. The state half has a trap.

One implementation means one static area. Static fields hang on the template's class record, shared by the whole type family. A static field written through `Box<int>` is readable through `Box<string>`, and the two instantiations overwrite each other's state.

NLang's handling: static fields on generic classes are banned outright, and each instantiation's state is left to the user layer to make up. The make-up is simple: write a non-generic helper class holding a `static Dict<string, int>` (a key-value table: string keys, integer values), and the generic method uses `typeName(T)` as the key — one instantiation, one cell.

This is not a problem NLang owns alone. Monomorphization answers it by construction: it already compiles the whole class once per instantiation, so each gets its own static area naturally; the other two routes each have their own patch.

Microsoft's answer hands each instantiation its own set at runtime: for a generic type, each closed generic type owns its own copy of the static fields ([the static modifier documentation](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/keywords/static)). Java closes the door from the other side: a static context may not touch the enclosing class's type parameter `T` ([the language specification §8.1.3](https://docs.oracle.com/javase/specs/jls/se21/html/jls-8.html#jls-8.1.3)).

NLang takes the middle: ban it, then compensate — and the compensation keys on the canonical name.

The compensation pattern in action looks like this: two `Sensor<int>` objects share one count cell, `Sensor<string>` holds a cell of its own.

```
import io;

class InstCounter {
    static Dict<string, int> counts = Dict();
    public static int bump(string key) {
        int cur = 0;
        if (InstCounter.counts.containsKey(key)) {
            cur = InstCounter.counts.get(key);
        }
        int next = cur + 1;
        InstCounter.counts.set(key, next);
        return next;
    }
}

class Sensor<T> {
    public T reading;
    public Sensor(T v) { this.reading = v; }
    public int hits() { return InstCounter.bump(typeName(T)); }
}

int main() {
    Sensor<int> a = Sensor(1);
    Sensor<int> b = Sensor(2);
    Sensor<string> c = Sensor("x");
    io.print(a.hits());
    io.print(b.hits());
    io.print(c.hits());
    return 0;
}
```

Actual output:

```
1
2
1
```

Referencing `T` inside a static method is hard because there is no receiver (no object handle). An instance method gets its descriptor from `this`; a static call has no such object, so the descriptor has no place to travel with. Yet a static method's signature may mention `T` — the signature allows it while the body cannot read it, and that gap must be filled.

The fix is a field in the frame. The call-frame record reserves a field for the type arguments of this call; the call site pushes the spelling in at frame entry, and the callee reads it from its own frame. With that field, `typeName(T)` inside a static method body has something to read. That field is the frame descriptor.

Qualified cross-class calls (like `Box<int>.staticTag()` in the example), static methods of generic interfaces, and generic free functions (top-level functions with type parameters) all use that same field. The call site's type arguments come from one of two places: a call that omits the type arguments, like `Box(7)`, infers `T` from the values passed in; a fully written call, like `Box<int>(7)`, takes the spelling directly.

Set beside Go, the division of labor gets clearer. Go attaches a hidden dictionary parameter to every generic call: a data object holding the runtime information for the type arguments, paired with the call and delivered by the compiler, invisible in the source. As noted earlier, this is the same word with a different referent from this post's route name "dictionary" — do not conflate them. Per [Go 1.18's dictionary implementation design](https://github.com/golang/proposal/blob/master/design/generics-implementation-dictionaries-go1.18.md), the dictionary parameter is never placed inside an instance object: on a direct call, even when the method has a receiver, it rides along as an extra parameter; on an interface method call, the dictionary parameter and the object are wrapped together into a closure (a function carried off together with the environment data it needs). In NLang that data hangs on the instance itself, and the call site pays extra only for calls without a receiver.

Seen side by side, Go and NLang differ only in where the bill lands: Go delivers the data with the call, NLang hangs it on the instance, and only calls without a receiver take on the call-site cost.

## 6. The division of labor among the four storage locations

Type information has four storage locations: compile-time folding, object-side descriptors, type-argument binding records, and call-site forwarding. Compile-time folding occupies no location at all — a concrete type already known at compile time needs no runtime storage. Laid out together, the four form the division-of-labor table for implementing the dictionary model.

| Storage location | Which question it answers | Where it is used | Cost |
| --- | --- | --- | --- |
| Compile-time folding | what this concrete type is called | construction sites, `typeName` arguments, and other positions fully known at compile time | no runtime cost |
| Object-side descriptor | what this instance's `T` is | instance methods, constructors, instance native methods (implementation provided by the host) | one side-table cell per record (host memory); one interning per instantiation |
| Type-argument binding record | for positions where the full spelling cannot be built at compile time, what to build | construction with `T` arguments inside method bodies, reading type names containing `T` | runtime assembly; the construction path also interns |
| Call-site forwarding | what `T` is in this call that has no receiver | `T` referenced in static method bodies and generic free function bodies | every frame carries the field; these calls resolve a descriptor once more before entering the frame |

The four are not a menu of mutually exclusive choices — each does its own job: anything settleable at compile time is not dragged to runtime, anything that can travel with the object does not go through the call site, and only calls without a receiver pay the call-site cost.

The division of labor obeys one rule: storage locations follow the syntax — wherever the syntax lets `T` be written, a storage location must be laid down to match. The rule also predicts: to find out how many more kinds of storage location a generics implementation still has to supply, you need not read the code first, only look at where its syntax allows `T` to appear.

The table works directly as a checklist. If your implementation has no answer for one row, the matching scenario is where the hole opens: without object-side descriptors, `T` cannot be read in instance methods; without call-site forwarding, `T` in static methods must simply be banned.

Read down, it is four storage locations each covering one span; read across the three routes, the costs look like this — the last column asks whether the runtime can take `T` out and use it as data.

| Route | Code size | Extra memory per instance | Per-call overhead | Usable as data? |
| --- | --- | --- | --- | --- |
| Monomorphization | one copy per instantiation, growing linearly with the number of instantiations | none | none, already specialized to the arguments | yes, fixed at compile time |
| Type erasure | one copy | none | none, the compiler inserts the conversions | no |
| Dictionary | one copy | one pointer per object | one extra descriptor read in instance methods | yes, looked up at runtime |

Reading the three rows: erasure saves the data, monomorphization saves the call, and the dictionary saves neither — in exchange, the runtime can answer "who are you".

Ordering matters too: the four storage locations share one identity standard. Lay storage locations before representation is settled, and each invents its own equality rules — comparisons across compilation units will break sooner or later.

## 7. Closing

Representation, storage location, and timing all say the same thing: find a home outside the code for what `T` actually is. Each falls into place: representation is the canonical name, and equality collapses into one pointer comparison; storage locations split by whether there is a receiver — construction sites attach the descriptor to the object, method bodies read it back from the frame descriptor, and calls without a receiver have the call site push it into the frame; on timing, whatever can be fully spelled at compile time is prepared at module load, with the construction instruction carrying the table index, and spellings containing type parameters are assembled at runtime per the type-argument binding record.

What the execution side gained is a batch of opcodes and one frame descriptor per frame; the evaluator's structure is untouched. Everything added is on the data side: an interning-managed data structure, plus a few entry points that read it.

Independent static state per instantiation, dedicated machine code per instantiation — the sharing model can give neither. Monomorphization has both; C#'s reification can at least give the independent static state, the copy the Microsoft static-modifier document cited above talks about. If the runtime needs no information about `T` at all, the whole descriptor machinery can be dropped — that trade belongs to erasure.

Whether the sharing model is worth it is judged in two steps. First: does the runtime's need for information about `T` actually exist? Printing a type name, per-instantiation counting, cross-instantiation equality — if none of these is used, fall back to erasure. Second: can the compensation keep static state affordable? If every access to static state adds a table lookup, at volume that is a real cost.

Set the three routes side by side, and the choice reduces to two variables.

| Does the runtime need to know `T`? | Can you accept extra generated code? | Which route |
| --- | --- | --- |
| yes | yes | monomorphization |
| yes | no | dictionary |
| no | yes | monomorphization or erasure, per the code-size budget |
| no | no | erasure |

To implement it, the order is: nail down representation first (canonical name, process-wide interning, identity is pointer); then lay down the four storage locations (open up construction-site writes and instance-side reads first, leaving call-site forwarding for last); and only then spread out the language-level features (compile-time folding, runtime reads, and references in static method bodies, unlocked step by step). Do it backwards — features first, storage locations patched in later — and each feature invents its own convention, and every one of them gets torn up in the end.

The identity machinery finally gets put to use in the runtime's type checking: how a cast to a concrete instantiation is decided, and how an exception handler catches a generic type — both belong to Part 3.

## References

* Java Language Specification §8.1.3 (static contexts and the restrictions on referencing them)[https://docs.oracle.com/javase/specs/jls/se21/html/jls-8.html#jls-8.1.3](https://docs.oracle.com/javase/specs/jls/se21/html/jls-8.html#jls-8.1.3)

* Microsoft docs: the static modifier (each closed generic type holds its own copy of static fields)[https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/keywords/static](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/keywords/static)

* Swift ABI: Type Metadata (metadata uniqueness and pointer comparison)[https://github.com/apple/swift/blob/main/docs/ABI/TypeMetadata.rst](https://github.com/apple/swift/blob/main/docs/ABI/TypeMetadata.rst)

* Go 1.18 Implementation of Generics via Dictionaries and Gcshape Stenciling [https://github.com/golang/proposal/blob/master/design/generics-implementation-dictionaries-go1.18.md](https://github.com/golang/proposal/blob/master/design/generics-implementation-dictionaries-go1.18.md)

* [Generic Types in NLang (Part 1): Choosing a Model](https://blog.csdn.net/DLite/article/details/170242246)

## Appendix: Glossary

1. **Dictionary**: one implementation route for generics. The code is compiled once, each instantiation keeps a separately queryable type record, and the runtime answers "which type is this" from the record. What sets it apart from type erasure is that the type information was not thrown away. NLang takes this route. The word comes from the hidden parameter Go's implementation passes along with each call ("the dictionary parameter" in the body); here "dictionary" names the route — the same word with a different referent from that hidden object, so do not mix them up.
2. **Monomorphization**: one implementation route for generics. The compiler expands the template per argument set, and each instantiation gets its own dedicated code. C++ and Rust take this route.
3. **Reification**: one implementation route for generics. The runtime materializes concrete types per instantiation; C#'s version shares code for reference types and keeps a separate copy for each value type. Monomorphization and reification both let the type arguments take shape per instantiation; they differ in who does the shaping and when: monomorphization expands at compile time in the compiler, reification creates during execution at the runtime.
4. **Type erasure**: one implementation route for generics. The code is compiled once, the type arguments are discarded after compilation, and at runtime `List<String>` cannot be told from `List<Integer>`. Java takes this route.
5. **Storage location**: where type information is kept at runtime. NLang uses four kinds, of which compile-time folding occupies no location: compile-time folding (the concrete type is known at compile time and leaves no runtime position), object-side descriptor (attached to the object), type-argument binding record (carried beside the instruction), and call-site forwarding (pushed into the call frame by the call site). One rule governs them: wherever the syntax allows `T` to be written, a storage location is laid down to match.
6. **Frame**: the small record block the runtime opens for each function call, holding parameters, locals, and the return position. The frame also has a field recording the type arguments involved in the call, called the frame descriptor.
7. **Slot**: the storage cell one field of an object occupies — 8 bytes, one machine word on a 64-bit machine. The heap is also organized as slots, one heap slot per record; when this post says just "slot", it means a field slot inside an object.
8. **Handle**: a reference to an object on the heap. Whether two class instances are "equal" is decided by whether their handles are the same, not by comparing object contents.
9. **Canonical name**: the standard runtime spelling of an instantiation. The template name and the type names in the arguments are written fully qualified (root-package types use the unqualified name), builtin types use the unqualified name, and nested instantiations and arrays are spelled in recursively. Two instantiations are the same exactly when their canonical names are the same.
10. **Intern**: the deduplication discipline for descriptors. Before creating one, the process-wide descriptor pool is consulted, and an existing entry with the same spelling is reused. After interning, the same spelling is the same pointer, and type equality reduces to a pointer comparison.
11. **Descriptor pool**: the interning table shared by the whole process — each canonical name has exactly one descriptor in the pool. Do not confuse it with the module-level descriptor table: the construction instruction carries an index into the module table; interning lands in this process-wide pool.
12. **Conservative scan**: the scanning method for storage positions whose content type is unknown. The 8 bytes are treated simultaneously as an integer and as a possible object handle; anything that looks like a handle to a live object is treated as one. It applies to `T` slots, because whether a slot holds the value itself or a handle depends on the type argument.
13. **Descriptor table**: the data structure that stores the list of instantiation descriptors with a module, its entries being canonical spellings or type-argument binding records. Both the construction instruction and the `typeName` instruction fetch by table index, and identical lines are merged into one at link time.
14. **Side table**: a single host-memory table shared process-wide, cell-parallel to the heap's row of records: if the heap's i-th record is an object, the side table's i-th cell holds its instantiation descriptor; if it is an array, the element type's descriptor. The table lives in host memory, outside the garbage collector's scan. Keeping the descriptor out of the object's own slots is what leaves the field offsets compiled into the bytecode untouched.
15. **Type-argument binding record**: assembly instructions carried beside an instruction, used where the full spelling cannot be built at compile time — constructing objects with `T` inside a method body, reading type names containing `T`. It records the template name and the source of each type argument; a source is written one of two ways, a constant spelling or "the n-th argument of the frame descriptor". Arrays and nested shapes wrap one more layer of source description around the outside. At execution the two kinds of position each take what they need: construction assembles a real descriptor and attaches it to the new object; the type-name read assembles a string and returns it.
16. **Frame descriptor**: the instantiation descriptor stored in the call-frame record. Instance frames carry the one on the receiver; method and function bodies with no receiver read the one the call site pushed into the frame, using it in place of the receiver that does not exist.
17. **Opcode**: the part of a bytecode instruction that says what the instruction does — effectively the instruction word.
18. **Class metadata**: the entry the runtime uses to describe a class. Plain classes are registered by fully qualified name; a generic class is registered by the template's unqualified name. The same kind of entry also covers interface records (for interfaces) and function records (for free functions). A generic template registers exactly one record of its kind, shared by all its instantiations.
19. **Host**: the program that embeds and drives the NLang runtime — the compiler and the interpreter, the two command-line tools, are hosts. Host memory is the memory the runtime requests directly from the system without the garbage collector; that is where the side table lives.

This discussion is based on NLang 0.13.x and may change later.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
