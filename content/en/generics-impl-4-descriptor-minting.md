---
slug: generics-impl-4-descriptor-minting
title: "Generic Types in NLang (Part 4): Minting and Binding the Generic Type Descriptor"
date: 2026-11-14
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/170780587
  date: 2026-11-14
translated: 2026-12-24
---

Inside the same method of the generic class `Factory<T>` sit two lines of code that look almost identical.

```text
Box<int> a = Box(7);
Box<T> b = Box(v);
```

When `T` is `int` and `v` is also 7, the two objects have exactly the same type and contents. Yet in NLang's disassembly the first construction instruction reads `boxes.Box<int>`, while the second carries only a number: `composition#2`.

The compiler plainly knows the caller passed an `int` — so why is the second object's type left undecided until runtime?

## 1. Type Information in Shared Code

Suppose the program also uses `Factory<string>`. If the compiler generated two separate method bodies, one for `Factory<int>` and one for `Factory<string>`, it could replace `T` with the concrete type in each one. That is exactly monomorphization, the scheme Rust uses when it compiles generic functions.

If the two calls share a single method body, the `T` on the second line has two possible values. Looking at that line alone, the virtual machine cannot tell whether it should create a `Box<int>` or a `Box<string>` this time.

One fix is for the caller to pass the needed type information along with the call. Go 1.18's generic implementation is one example: the compiler prepares dictionaries for the shared code. If a function body needs the runtime type of `[]T`, the dictionary can carry the slice's type information with the arguments already substituted, so the function can look up the type it needs while executing.

NLang also lets shared code take its type arguments from the calling context, but it splits the information needed to construct `Box<T>` across two places. The compiler records in the module how to compose the type; the virtual machine fetches the value of `T` from the current call frame when it executes the construction instruction. The payoff is that one record can be reused by different calls. The price is that when execution reaches this point, the virtual machine still has to complete a type binding.

## 2. Two Construction Instructions

Complete the opening snippet and save it as `boxes.n`. `Box`'s `name()` method returns its own generic type name, which makes the result of each construction easy to observe.

```text
import io;

class Box<T> {
    public T value;
    public Box(T v) { value = v; }
    public string name() { return typeName(Box<T>); }
}

class Factory<T> {
    public void show(T v) {
        Box<int> a = Box(7);
        Box<T> b = Box(v);
        io.print(a.name());
        io.print(b.name());
    }
}

int main() {
    Factory<int> fi = Factory<int>();
    Factory<string> fs = Factory<string>();
    fi.show(7);
    fs.show("abc");
    return 0;
}
```

Run `ncc build boxes.n` to compile, then `nvm boxes.ncu` to run it. The first two lines come from `fi.show(7)`, the last two from `fs.show("abc")`. The `boxes` in the output is the module name.

```text
boxes.Box<int>
boxes.Box<int>
boxes.Box<int>
boxes.Box<string>
```

The first call shows no difference. On the second call, `a` is still a `Box<int>`, and only `b` follows `Factory`'s type argument and becomes a `Box<string>`.

Run `ndisasm -func show boxes.ncu` and pull the two object-allocating instructions out of the single `show` method body.

```text
0008: new 64 class=0 Box desc=boxes.Box<int>
0035: new 64 class=0 Box desc=composition#2
```

Both instructions read `class=0 Box`. The 0 locates `Box`'s class definition, but it cannot tell `Box<int>` from `Box<string>`. Telling the two apart takes a piece of metadata that records the concrete type arguments: a **type descriptor**.

The `desc` field of both instructions actually holds an index into the module's descriptor table. The disassembler looks the entry up and chooses how to display it based on what the entry contains.

- A **static entry** records a type that is already settled. The entry referenced by the first instruction stores the full type name `boxes.Box<int>`, so the disassembler prints it directly.
- A **composition record** describes how to build a type. The record referenced by the second instruction names the template `boxes.Box` and says the first type argument must come from the current `Factory` instance's type information. The 2 in `composition#2` is that record's index in the table.

![Two new instructions in the same show method body. The first takes the descriptor for Box<int> directly; the second derives the descriptor for Box<int> or Box<string> from the T in the current call frame.](/assets/img/generics-impl-4-descriptor-minting/generics_minting_binding-en.png)

The easiest thing to confuse here is **where the object's value and the type arguments come from**. The `v` in `Box(v)` supplies the value to store in the object; the `Box<T>` on the left gives the type being constructed. Even though the runtime can see which object `v` points at, it cannot infer `T` from that.

Add two classes to the same file, then put the following two calls before `return 0;` in `main`.

```text
// class definitions go before main
class Animal { }
class Cat : Animal { }

// the following two lines go inside main
Factory<Animal> f = Factory<Animal>();
f.show(Cat());
```

The last output line is `boxes.Box<boxes.Animal>`. The object passed in is a `Cat` instance, but `Factory`'s type argument is `Animal`. If the virtual machine constructed a `Box<Cat>` from the object's actual type, it would change what `Box<T>` means in the source.

## 3. When Type Parameters Are Bound

Back to the original two lines. They sit in the same method of the same generic class, yet only one of the instructions needs a composition record. The compiler's test is **whether the target type still contains a type parameter that must come from the calling context**.

Nested types obey the same rule. For example, write `Box<Box<T>> c = Box(b);` after `b` is created. The outer and inner templates are both settled, but as long as there is a `T` anywhere inside, the whole type waits for runtime. Change it to `Box<Box<int>>` and the compiler writes out the full type name directly.

Restore the original program, change only `a`'s declaration to `Box<T> a = Box(v);`, recompile, and look at the two `new` instructions again.

```text
0006: new 64 class=0 Box desc=composition#1
0033: new 64 class=0 Box desc=composition#1
```

Now both constructions read `T` from the same place and substitute it into `Box`. The compiler keeps a single composition record and both instructions reference it. The record's number changes from 2 to 1 as well. That number is meaningful only within the current artifact's table; it cannot be used to decide whether two compilations produced the same type.

## 4. Merging Descriptors Across Modules

Suppose modules A and B both reference `boxes.Box` defined in the same library. They compile separately, each numbering its descriptor table from 0. When the linker merges the two tables, it runs into both cases at once.

![The two modules' local descriptor tables merged into one. Entry 0 of A and entry 0 of B stand for different types, while A's entry 1 and B's entry 0 merge into a single Box<string> entry.](/assets/img/generics-impl-4-descriptor-minting/generics_minting_linking-en.png)

Take the two entry 0s first. A's entry 0 means `Box<int>`, B's means `Box<string>`. If the original indices were reused as-is, B's instructions meant to create a `Box<string>` would end up with the descriptor for `Box<int>`.

Now look at the two green records in the picture. Their local indices are 1 and 0, but both record `boxes.Box<string>`. The linker keeps one copy and rewrites B's instructions that referenced local entry 0 to point at entry 1 of the merged table. This step is **relocation**.

How the linker decides whether two records can merge depends on what they record.

| Entry | What the linker compares | Why |
|---|---|---|
| Static entry | The canonical type name, covering the template's qualified name and all type arguments | Different packages can each define their own `Box` |
| Composition record | The record's full encoding, including the template and where each type parameter comes from | Taking the first type parameter and taking the second can give different results |

For example, one method of `Pair<K, V>` constructs both `Box<K>` and `Box<V>`. Even if some call happens to bind `K` and `V` both to `int`, the linker must not merge those two composition records. Switch to `Pair<int, string>` and the two constructions need different descriptors.

## 5. What the Runtime Can Cache

The opening program leaves one question. On the first call to `show`, the static entry and the composition record both end up with `Box<int>`. Will the virtual machine keep two identical descriptors for them?

NLang builds a cache aligned with the descriptor-table indices when it loads a module. For a static entry, the virtual machine looks up the descriptor by canonical type name, creates it only when the lookup misses, and stores the pointer in the cache. Making the same type reuse one descriptor is called **interning**.

The cache slot for a composition record is left empty. When the second `new` runs, the virtual machine reads `T` from the current call frame, composes the full type name, and looks it up in the same intern pool. The first call yields `boxes.Box<int>` and reuses exactly the descriptor the static entry already obtained. The two `Box` objects are allocated separately; only the descriptor is shared.

Why not just write the pointer it just looked up back into the cache slot for `composition#2`? Because the second call still goes through this instruction, only now `T` has become `string`. A cache keyed on index 2 alone would wrongly reuse `Box<int>` on the second call.

So the composition record itself can be reused, but the bound result depends on the calling context. To cache bound results, the cache key has to identify the record and also carry the type arguments it actually used.

## References

- [The Rust Programming Language · Monomorphization of Generic Code](https://doc.rust-lang.org/book/ch10-01-syntax.html#performance-of-code-using-generics)
- [Go 1.18 Generic Implementation · Dictionaries and Code Sharing](https://go.googlesource.com/proposal/+/master/design/generics-implementation-dictionaries-go1.18.md)
- [Generic Types in NLang (Part 1): Choosing a Model](https://blog.csdn.net/DLite/article/details/170242246)
- [Generic Types in NLang (Part 2): Instantiation Sharing](https://blog.csdn.net/DLite/article/details/170657445)
- [Generic Types in NLang (Part 3): The Runtime Safety Net](https://blog.csdn.net/DLite/article/details/170770343)

The examples and descriptions in this post correspond to NLang 0.13.x and may change. The disassembly output comes from NLang 0.13.24; instruction offsets and table indices may shift with compiler versions.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
