---
slug: precompiled-headers-efficiency-vs-cohesion
title: "Precompiled Headers: Efficiency or Cohesion?"
date: 2010-11-18
series: C/C++ Programming
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/6018523
  date: 2010-11-18
translated: 2026-12-23
---

When working on projects with Visual C++, a common way to speed up the compilation of C/C++ headers is to gather the frequently used headers into a single header file, designate it as the precompiled header, and have the rest of the program include that precompiled header directly — compilation gets faster as a result.

However, if the precompiled header is used carelessly, it has at least two drawbacks:

1. **Coupling between modules increases: headers that are not needed get pulled in anyway.** This is because a precompiled header typically aggregates many different headers — whether or not your module uses them.
2. **It entangles program logic with compilation mechanics.** First, a header is usually a module's external interface, so which headers a file includes should reflect logical dependencies in the program, not compilation dependencies. Second, since VC precompiled headers are conventionally named with a `pch` suffix, this further violates the "single responsibility" principle of module design. Such a header reflects compilation-optimization dependencies more than program-logic dependencies.

That said, not every compiler mixes precompilation with program logic the way VC does. GCC's precompiled-header mechanism, for instance, is decoupled from the way headers are included. With GCC we precompile exactly the headers we care about; if the program includes one of those headers, the precompiled form is picked up automatically; if not precompiled, the program simply compiles the header the conventional way. Borland's C++ and Delphi compilers presumably use a precompilation mechanism similar to GCC's, but go further: virtually every header is compiled only once, precompilation happens automatically, and builds are faster still.

To avoid the usage limitations of VC-style precompiled headers, I suggest the following programming principles for large projects:

1. Do not use a precompiled header for includes internal to a module; between modules, a precompiled header is fine.
2. Headers included across modules should not carry a `pch` suffix; their names should reflect the meaning of the module itself — modeled on the design and naming of `windows.h`.
