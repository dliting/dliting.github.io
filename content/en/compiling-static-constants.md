---
slug: compiling-static-constants
title: "Compiling Static Constants"
date: 2014-03-04
series: Compilers
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/20451219
  date: 2014-03-04
translated: 2026-12-23
---

I have recently been designing a scripting language with C#-like syntax; we call it the N language, or nlang for short. There are several points to note about compiling and initializing static constants, which I record in this post. For brevity, "constant" below means "static constant".

First, consider several forms of static constant definitions that nlang supports:

```csharp
static const float BASE_FACT     = 3.1415927;           // 1
static const float SCALE_IN_FACT = 2.53 * BASE_FACT;    // 2
static const uint  MAX_CONN      = getConfigConn();     // 3
static const Bar   MY_BAR        = {1, "a bar"};        // 4
```

For expression 1, handling is trivial: at compile time, simply substitute the literal constant.

For expression 2, it seems the value could be fixed at compile time, but in fact it cannot. Suppose the language supports dynamic linking, expression 1 lives in module A, and expression 2 lives in module B. If expression 1 changes and module A is recompiled on its own, then without recompiling module B we cannot guarantee that expression 2 is updated correctly. In this situation, the value of the constant expression can only be determined at link time.

For expression 3, which depends on runtime configuration, the value must obviously be determined at runtime.

Expression 4 is an object constant; to initialize its RTTI information, its value must also be determined at runtime.

To support the features above, we need to answer these questions:

- How do we handle constant definitions that depend on other, non-literal constants?
- How do we handle constants that depend on functions?
- How do we handle object constants?

While solving these problems we must also keep the language simple, avoiding overly complicated rules; and performance cannot be neglected either.

Below are the rules and methods finally adopted.

First, we define the compile-time **determining transformations**:

1. identity;
2. the built-in functions corresponding to primitive-type operators (`+ - * /` etc.).<sup>[1]</sup>

Second, we define compile-time **determinability**:

1. Primitive-type literal constants can be determined directly at compile time.

For example:

```csharp
static const int A = 100;
static const string KITTY_NAME = "Tommy";
```

2. A determining transformation applied to literal constants can be determined directly at compile time.

For example:

```csharp
static const int X = 1234 + 5678;  // integer addition is a determining transformation
```

3. A determining transformation applied to a constant already determined within the same compilation unit can be determined directly at compile time.

For example:

```csharp
static const int X = 1;
static const int Y = X + 1;  // Y is compile-time determinable, because X is already determined in the same compilation unit
```

Then, for other non-literal constants of simple type — constants depending on functions, say — two cases are distinguished:

1. If the dependency can itself be determined at compile time, compute and determine the value at compile time.
2. If it cannot, determine the value uniformly at module-load time.<sup>[2]</sup>

The dependency determination above proceeds recursively, and a circular dependency is reported as a compile error.

Finally, object constants, since they need their RTTI information set up, are determined uniformly at module-load time.

Notes:

[1] When further optimizing later, we can relax this along the lines of the C language. For example, some built-in functions — `cos()` and the like — could also qualify as determining transformations, or this could be generalized through Annotation support.

[2] Determination at module-load time happens after dynamic linking and before the user's module-initialization function runs. Before this processing, all undetermined static values are initialized to their defaults.
