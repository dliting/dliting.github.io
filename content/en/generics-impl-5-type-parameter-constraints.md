---
slug: generics-impl-5-type-parameter-constraints
title: "Generic Types in NLang (Part 5): Constraining Type Parameters"
date: 2026-12-21
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172810280
  date: 2026-12-21
translated: 2026-12-24
---

When the compiler checks `a + b` in an ordinary function, it can decide how to do the addition from the types of the two operands. Swap in a generic function, and all the compiler may see is a `T`. How does it know this line of code is legal? And if integers and floats share one copy of the bytecode, how does the virtual machine know which kind of addition to execute?

Take NLang's generic function `add` as an example.

```nlang
T add<T: number>(T a, T b) {
    return a + b;
}
```

In the call `add<int>(100, 28)`, `T` is the type parameter, `number` is its constraint, and `int` is the type argument the caller supplies. Each of the three has its own use. One and the same constraint has two uses. For the author of the function, it says which operations the body may use. For the caller, it limits which types may be passed to the function.

![The compiler checks the function body and the call site against the same constraint; when executing the shared instruction, the VM takes the actual type from the call frame](/assets/img/generics-impl-5-type-parameter-constraints/generics_constraint_flow-en.png)

## 1. How the Compiler Represents Constraints

When parsing `add`'s declaration, the compiler must tie every `T` in the two parameters and in the return type back to the same type parameter. NLang numbers type parameters in declaration order and stores their constraint lists in the same order. Reduced to a table, `add`'s declaration shows how the pieces link up.

| Position in the declaration | What the compiler records |
| --- | --- |
| Type parameter `T` | index 0, with one entry `number` in its constraint list |
| Parameters `a`, `b` | both reference type parameter 0 |
| Return value | references type parameter 0 |

`number` and `ordered` are NLang's built-in **family constraints**. The compiler represents a type family with a single tag and consults that family's member table when checking a concrete type. `number`'s table holds the 8 integer types plus `float` and `double`. A declaration therefore only needs to store the family tag, and every function shares one member table.

Class or interface constraints need to store more. `T: Comparable<T>`, for example, must name the interface `Comparable` and also remember that its type argument is the current `T`. If only the interface name were kept, the compiler could not tell `Comparable<Doc>` from `Comparable<int>`.

## 2. The Function Body and the Call Site

The compiler must use one and the same constraint from two directions.

**Checking the body, the constraint is a given.** The compiler follows the types of `a` and `b` to type parameter 0 and learns that it is constrained to `number`. NLang defines operation rules for exactly this case: two numbers both of type `T` may be added, and the expression's type stays `T`. So `a + b` is legal, and the result matches the return type the function declares.

**Checking a call, the constraint is a condition the caller must meet.** For `add<int>(100, 28)`, the compiler must confirm that `int` belongs to `number`, and also check that 100 and 28 can be passed to the two `int` parameters.

Even after the body is rewritten as `return a;`, `add<string>(“a”, “b”)` still fails to compile. The addition is gone, but the declaration's `T: number` still rules out `string`.

When modules are compiled separately, the caller may never see the function body at all. NLang writes `T` and its constraint `number` into the module's function record. On importing `add`, the compiler rebuilds the declaration from that record and can check the calls.

Java erases types — how does its compiler read constraints back out of a `.class` file? Put `static <T extends Number> T first(T a, T b) { return a; }` in a class `Pick`, compile it, and run `javap -v Pick`. The method carries two copies of its type information. In the descriptor the JVM uses to invoke the method (`descriptor`), both parameters and the return type have been erased to `Number`. The generic signature (`Signature`) still preserves `T extends Number` and the correspondence among the three occurrences of `T`.

So with nothing but `Pick.class` in hand, `javac` can still compile `Integer n = Pick.first(1, 2);` and inserts a `checkcast` after the call instruction to convert the return value back to `Integer`.

## 3. How the Shared Instruction Picks the Addition

So far the compiler has accepted `a + b` in the function body. One implementation question remains. `add<byte>` and `add<int>` have to handle integers of different widths, yet NLang generates only one copy of the bytecode for `add`.

Save the complete program below as `sum.n`, build the module `sum.ncu` with the compiler (`ncc build sum.n`), run it with the virtual machine (`nvm sum.ncu`), and use the disassembler (`ndisasm sum.ncu`) to look at the two generic calls.

```nlang
import io;

T add<T: number>(T a, T b) {
    return a + b;
}

int main() {
    byte x = 100;
    byte y = 28;
    int direct = x + y;
    int generic = add<byte>(x, y);
    int wide = add<int>(100, 28);
    io.print(direct);
    io.print(generic);
    io.print(wide);
    return 0;
}
```

The excerpt below keeps the two call instructions and the addition instruction they both execute. `base` is the starting argument slot, `desc` is the call-site descriptor index, and `0xFFFF` means this call carries no descriptor; in both calls these two fields are identical, and the two calls differ only in `own`. `add_t` is the addition instruction inside the shared body that dispatches on the type argument. `add<int>` is the addition instruction for the concrete kind; it shares its spelling with the call syntax `add<int>(...)`, and in the disassembly it names the instruction.

```text
sum.main
0070: call [0] sum.add base=40 desc=0xffff own=0x0
00a8: call [0] sum.add base=40 desc=0xffff own=0x1

sum.add
000c: add_t dst=16 ordinal=128 lhs=16 rhs=64
```

Both `call`s point to entry 0 of the function table, `sum.add`. The difference is the `own` field, an index into the module's type descriptor table. Reading `sum.ncu` with NLang's module loader (the `ModuleLoader` class in the code) lists its descriptor table `descriptorTable`. The second column below is each record's `spelling` field, the descriptor's string form.

| Table index | `spelling` (type descriptor) | The value of `T` in this call |
| --- | --- | --- |
| 0 | `sum.add<byte>` | `byte` |
| 1 | `sum.add<int>` | `int` |

At call time, the virtual machine associates the chosen descriptor with the newly created call frame. Once inside `sum.add`, `add_t` must also say which type parameter to use. Its `ordinal` is 128, written `1000 0000` in 8-bit encoding. The highest bit being 1 means read the function's own type parameter; the remaining seven bits being 0 means take the first one.

Methods of generic classes encounter two sets of type parameters at once. The `Box<E>` below carries a method with a type parameter of its own:

```nlang
class Box<E: number> {
    public E v;
    public Box(E x) { v = x; }
    public E dbl() { return v + v; }
    public R plus<R: number>(R a, R b) { return a + b; }
}
```

After compilation, `dbl` and `plus` each contain one `add_t`. `dbl`'s `ordinal` is 0 and reads the class's `E`; `plus`'s `ordinal` is 128 and reads the method's own `R`. A highest bit of 0 means look in the class's type parameters; 1 means look in the method's own. The low seven bits of both are 0, each taking the first parameter of its set.

Back to `sum.add`: **`own` selects the descriptor for this call, and `ordinal` then selects one type argument from it.** The two runs carry exactly the same `ordinal`, yet read out `byte` and `int` respectively.

The virtual machine maps the type it reads out to a table index and calls the matching function from the addition operation table `kAddTable`. The ordinary addition instruction `add<int>` uses this same table; the type comes directly from the instruction.

The choice of addition could also be made at compile time. The Rust compiler `rustc` usually applies **monomorphization**. When the same generic `add` is used for both `i32` and `f64`, the compiler generates an instance for each of the two types, each calling the concrete type's addition. That skips NLang's step of reading a type and consulting a table at run time in `add_t`; the price is that the more instances there are, the larger the generated code may become.

## 4. The Cost of Loosening a Constraint

Change `T: number` in `sum.n` to `T: ordered` (`ordered` admits more types than `number`), and the type arguments at both call sites are still legal — yet the compiler now reports an error at `a + b` inside the body of `add`:

```text
operator "+" is not available for the type parameter "T" under its constraint.
```

Even if `main` is simplified to `int main() { return 0; }`, with nothing calling `add`, the error persists. The reason lies in the two directions of checking from earlier.

![ordered covers number plus char, string, and enums. Both constraints support comparing values of one type parameter; only number supports same-type addition](/assets/img/generics-impl-5-type-parameter-constraints/generics_constraint_checks-en.png)

From the caller's side, `ordered` allows more types in. From the function body's side, the compiler can actually infer fewer conditions from it. Take `enum Color { Red, Green }`, where the two enum values default to 0 and 1. Write `Color.Red + Color.Green` directly and NLang emits an integer addition instruction, yielding the `int` value 1. Even though this specific expression can be added, the result type has already changed. The compiler cannot prove that adding any two `T: ordered` values yields a result of type `T`.

NLang stipulates directly which operations each family constraint allows. Go's generics let programmers write out type sets: `T interface{ ~int | ~string }` admits types whose underlying type is `int` or `string`. Every type in the set supports same-type `+`, so `return a + b` can be written. With integers it adds; with strings it concatenates.

### Same-Type Addition, Same-Type Result?

When designing generic constraints, whether `+` may be used and whether the result can be returned as `T` have to be considered separately.

Java's `<T extends Number>` hits trouble at the first step. Numeric addition requires operands that are primitive numeric types, or that unbox to primitive numeric types. `Integer` unboxes to `int`; `BigDecimal`, which extends `Number` just the same, does not. The compiler knows only that `T`'s bound is `Number`, cannot settle on a legal unboxing conversion for an arbitrary `T`, and rejects `a + b`.

Calling `a.intValue() + b.intValue()` explicitly hits a second problem. The result is an `int`, which cannot be returned directly as `T`, and a `Double` with a fractional part would also lose its fraction. To preserve `T`, the caller can pass in a `BinaryOperator<T>` and let the generic method call `op.apply(a, b)`.

Rust writes both conditions into the same constraint.

```rust
fn add<T: std::ops::Add<Output = T>>(a: T, b: T) -> T {
    a + b
}
```

`Add`'s right-operand type defaults to the type itself. Writing just `T: Add` lets two `T` values be added, but implementors may still choose another result type. Only with `Output = T` added can the compiler confirm that the return value matches the declaration. C#'s `IAdditionOperators<TSelf, TOther, TResult>` spells out all three positions, and `where T : IAdditionOperators<T, T, T>` states the same requirement.

## 5. Relations Between Type Parameters

Checking `add<int>` earlier only meant looking up `int` in a type family's member table. When the call happens inside another generic function, what gets passed to `add` may itself be a type parameter.

```nlang
T add<T: number>(T a, T b) { return a + b; }   // back to the number version from the start
U twice<U: ordered>(U x) { return add<U>(x, x); }
```

The compiler must now prove that any type that can be passed to `twice` can also be passed to `add`. **Checking a concrete type asks whether it belongs to a set; checking a type parameter asks whether one set is contained in the other.**

NLang writes the containment between the two built-in families directly as decision rules: the same family matches, and `number` can satisfy `ordered`'s requirement. What is needed here runs the opposite way. `U` could be `string`, and `add<string>` is illegal, so the compiler rejects `add<U>` even though `main` never calls `twice`.

If `twice` only needs to double numbers, tightening the constraint to `U: number` makes it pass. If it should support any ordered type, you still have to say how two values combine — for example, by having the caller pass in an operation.

### Different Types Under One Constraint

One more easily confused example. Add the function below on its own to the `sum.n` from §3 (setting aside §4's changes to the constraint for now), and the compiler rejects `a + b`.

```nlang
K sum<K: number, V: number>(K a, V b) {
    return a + b;
}
```

In NLang 0.13.24, the diagnostic here reads `values of different type parameters cannot be compared`. The wording is misleading: the error is triggered by the two different type parameters in the addition expression.

`K` and `V` are both constrained to `number`, yet they may turn out to be `int` and `double`. Even if the two were allowed to mix under ordinary numeric rules, the result would not necessarily be returnable as `K`. NLang's current same-type generic addition requires both sides to reference the same type parameter, and `add_t` encodes only a single `ordinal`.

If the function truly needs both parameters to share one type, the `add<T: number>` from the beginning already says exactly that. If mixed computation is needed, convert both arguments to a chosen common type before calling `add`.

### Type Parameters in an Interface

A constraint can also be used to check method calls. Suppose there is a document type `Doc`, and we want to pick the document that sorts first from two, with the comparison supplied by the document type itself.

```nlang
interface Comparable<U> {
    public bool less(U other);
}

T min<T: Comparable<T>>(T a, T b) {
    if (a.less(b)) { return a; }
    return b;
}
```

The interface's type parameter is deliberately spelled `U` and the function's `T`, to make the two substitutions easy to follow. Checking `a.less(b)`, the compiler substitutes the function's `T` for `U` according to `Comparable<T>`, and `b` fits exactly. Checking `min<Doc>`, the function's `T` is then substituted for `Doc`, and the constraint becomes `Comparable<Doc>`.

NLang checks this constraint against declared interface implementations. Even if `Doc` had a `less` method with the same signature, it would still have to implement `Comparable<Doc>` to satisfy the constraint. If a parameter also declares `T: A & B`, the compiler checks each entry of the constraint list from earlier and requires both to hold.

## 6. Where Constraint Checking Stops

Revert the experimental edits to `sum.n`, and run `ncc build sum.n` and `nvm sum.ncu` again. All three results are stored into `int` variables, yet the outputs come out as `128`, `-128`, and `128` in that order.

| Assignment statement | Type of the addition expression | Value stored in the variable |
| --- | --- | --- |
| `int direct = x + y;` | `int`; the two `byte`s are widened to `int` before adding | 128 |
| `int generic = add<byte>(x, y);` | `byte`; `T` inside the body is `byte` | −128 |
| `int wide = add<int>(100, 28);` | `int`; `T` inside the body is `int` | 128 |

NLang's `byte` is an 8-bit signed integer. Both 100 and 28 fit in a `byte`, but their sum exceeds the maximum 127. `add<byte>` keeps the low 8 bits, `1000 0000`, which read as signed two's complement is −128. After the function returns, widening it to `int` still gives −128.

Why can `byte x = 100;` compile while `byte z = x + y;` cannot? The compiler can check directly whether the integer literal 100 falls within `byte`'s range, but that rule applies to literals only. The type of `x + y` is `int`; to narrow the result to `byte` it must be written explicitly as `byte z = (x + y) as byte;`, and then `z` is −128.

To make the generic call produce 128 as well, change the initialization to `int generic = add<int>(x, y);`. Now both parameters are `int`: `x` and `y` are converted to `int` when passed in, and the addition runs as `int` too.

The three lines below are exactly the three assignments in §3's `sum.n` `main`, and what the diagram after them shows. The two `byte`s being added in `main` are still 100 and 28:

```nlang
int direct = x + y;
int generic = add<byte>(x, y);
int wide = add<int>(100, 28);
```

![Diagram of the two generic calls' return values and the conversions on assignment](/assets/img/generics-impl-5-type-parameter-constraints/generics_generic_call_returns-en.png)

### Literals Out of Range

If a number outside `byte`'s range is written directly into the function body, the virtual machine catches the problem before the addition runs. Save the program below as `bump.n`, and run `ncc build bump.n` and `nvm bump.ncu`.

```nlang
import io;

T bump<T: number>(T a) {
    return a + 300;
}

int main() {
    io.print(bump<int>(7));
    io.print(bump<byte>(7));
    return 0;
}
```

The first call prints `307`; the second throws a `DomainException`. In this expression NLang requires the literal 300 to take part in the operation as a value of `T`. 300 can be represented as an `int`, but not as a `byte`. The compiler keeps that check inside the shared body, and `ndisasm bump.ncu` shows it running before the addition.

```text
bump.bump
0006: const_i32 300
000e: check_literal_domain slot=56 ordinal=128 form=0 name=1
0015: add_t dst=8 ordinal=128 lhs=8 rhs=56
```

The last two instructions both reference the function's first type parameter with `ordinal=128`. `check_literal_domain` first checks whether 300 can be represented as this call's `T`; when the check fails, `add_t` never executes at all. In the instruction, `slot` is the slot holding the literal, `form` is the literal's lexical kind (0 for int32, 1 for long, 2 for ulong, 3 for float, 4 for double), and `name` is the index of the parameter name in the string pool, used to name it when the check fails. In `add<byte>(x, y)`, it is the result that goes beyond `byte`; in `bump<byte>`, it is a literal taking part in the operation.

### A Constraint That Is Too Broad

One more kind of error can be avoided by refining constraints. In NLang 0.13.24, if both `a` and `b` have type `T`, then as long as `T: number` is declared, the `a & b` in the function body below compiles.

```nlang
T bitAnd<T: number>(T a, T b) {
    return a & b;
}
```

`float` also belongs to `number`, so a call passes the type check. At run time, the virtual machine finds no implementation for floating-point numbers in the bitwise-and operation table, and only then throws an exception.

One way to improve this is to define a separate type family for integers and let only type parameters under an integer constraint take part in bitwise and. A function still declaring `T: number` would then fail at `a & b` in the body of `bitAnd`; switch to the integer constraint, and the body passes while a call passing `float` is rejected instead.

When designing generic interfaces, read the constraints back from the operations the body uses: picking the smaller needs only comparison, summing also has to pin down a result type, and bitwise and needs integer operations. Write those requirements precisely into the declaration, and even when callers hold nothing but the compiled module, the compiler can point out which capability is missing at the wrong call site.

## References

* From the Java Language Specification and the Java Virtual Machine Specification: [type erasure](https://docs.oracle.com/javase/specs/jls/se21/html/jls-4.html#jls-4.6), [method descriptors](https://docs.oracle.com/javase/specs/jvms/se21/html/jvms-4.html#jvms-4.3.3), and [the Signature attribute](https://docs.oracle.com/javase/specs/jvms/se21/html/jvms-4.html#jvms-4.7.9)
* From the Rust compiler development guide: [monomorphization and instance collection](https://rustc-dev-guide.rust-lang.org/backend/monomorph.html)
* From the Go language specification: [type sets](https://go.dev/ref/spec#General_interfaces) and [operators](https://go.dev/ref/spec#Operators)
* From the Java Language Specification: [type variables](https://docs.oracle.com/javase/specs/jls/se21/html/jls-4.html#jls-4.4), [unboxing conversions](https://docs.oracle.com/javase/specs/jls/se21/html/jls-5.html#jls-5.1.8), and [additive operators](https://docs.oracle.com/javase/specs/jls/se21/html/jls-15.html#jls-15.18)
* The Rust standard library's [Add](https://doc.rust-lang.org/std/ops/trait.Add.html) and .NET's generic math interface [IAdditionOperators](https://learn.microsoft.com/en-us/dotnet/api/system.numerics.iadditionoperators-3)
* [Generic Types in NLang (Part 1): Choosing a Model](https://blog.csdn.net/DLite/article/details/170242246)
* [Generic Types in NLang (Part 2): Instantiation Sharing](https://blog.csdn.net/DLite/article/details/170657445)
* [Generic Types in NLang (Part 3): The Runtime Safety Net](https://blog.csdn.net/DLite/article/details/170770343)
* [Generic Types in NLang (Part 4): Minting and Binding the Generic Type Descriptor](https://blog.csdn.net/DLite/article/details/170780587)

The examples and diagnostics in this post correspond to NLang 0.13.24.

## Getting and updating

* Repository: [github.com/dliting/nlang](https://github.com/dliting/nlang)

* Downloads: [github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)
