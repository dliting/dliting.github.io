---
slug: open-sourcing-nlang
title: "Open-Sourcing a Statically Typed Language: NLang"
date: 2026-08-30
series: Compilers
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/164192678
  date: 2026-08-30
translated: 2026-12-23
---

Years ago, while writing a game engine, I built a scripting language inside it. Recently I split it out of the engine, tidied it up into a standalone project, and put it on GitHub: [https://github.com/dliting/nlang](https://github.com/dliting/nlang).

NLang is a complete language project with four parts:

- **The language**: statically typed, with syntax similar to C# and Java
- **The compiler (ncc)**: a full compiler front end that compiles source code into custom bytecode
- **The virtual machine (nvm)**: the runtime that executes the bytecode, plus a bytecode disassembler (ndisasm)
- **The IDE (nide)**: a Qt5-based desktop development environment with a built-in offline documentation site — you can get started by following the intro chapters

Everything a language ought to have, it has. The core features of Java or Python are essentially all covered: classes and inheritance, interfaces, enums, generic containers (List, Dict), exception handling (try/catch/finally), function references (Func), foreach, switch, string interpolation. The standard library currently has three namespaces — io, math, fs — plus a set of string methods.

A small example, summing the numbers in a list:

```text
import io;

int main() {
    List<int> xs = [3, 1, 4, 1, 5];

    int total = 0;
    foreach (int x in xs) {
        total += x;
    }
    io.print(total);              // 14
    return 0;
}
```

The implementation used to be C++11 and has since been upgraded to C++17: lexing and parsing are built on Flex/Bison, while semantic analysis, code generation, and the virtual machine are hand-written; I tidied the project up with the help of AI tools. Today I released v0.1.0: both the Windows installer and the no-install zip are up on GitHub Releases.

The main motivation for open-sourcing is teaching and research — it can be used to study how various language features are implemented, and it doubles as an archive of a personal project. MIT licensed; anyone interested is welcome to take a look:

- Repository: [https://github.com/dliting/nlang](https://github.com/dliting/nlang)
- Downloads: [https://github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

The roadmap ahead includes lambdas/closures, user-defined generics, LSP, and a Linux port. No rush — one step at a time.
