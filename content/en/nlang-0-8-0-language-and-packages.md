---
slug: nlang-0-8-0-language-and-packages
title: "NLang 0.8.0: Language Polish and the Package System"
date: 2026-10-08
series: NLang
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/167270908
  date: 2026-10-08
translated: 2026-12-23
---

Over recent rounds of iteration from v0.5.0 to v0.8.0, NLang delivered no flashy feature pile-ups — everything focused on language polish and the extension mechanism, across four core directions: type safety, runtime performance, engineering workflow, and interaction experience. From restructuring the underlying types of strings and arrays, to complete end-to-end UTF-8 support, to a brand-new package management system and upgraded interactive-program capabilities, the classic shortcomings of a statically typed scripting language were filled in one by one.

This post walks through the core upgrades of these major versions and introduces NLang's recent evolution.

## 1. Strings became GC-managed immutable objects (v0.7.3)

In older versions, NLang's string concatenation had an obvious performance flaw: loop-driven concatenation caused severe performance degradation and memory accumulation. v0.7.3 rebuilt the underlying string mechanism from the ground up, defining runtime strings as GC-managed immutable objects, greatly improving the behavior of long-running programs.

The most visible gain is concatenation performance: the old `s = s + x` logic copied the entire old string each time, so repeated concatenation in a loop cost O(n) each round; the new version adopts a transparent concat-node mechanism — concatenation becomes an O(1) lightweight write, and content is flattened only once, on first read, thoroughly dissolving the loop-concatenation bottleneck.

A short-string interning policy was added at the same time: strings of 40 bytes or shorter are automatically cached and reused, and equality checks (`==`) between interned strings compare handles directly, with no character-by-character comparison — a big win for string-heavy hot paths, and an end to unbounded memory growth in long-running programs.

## 2. Arrays became first-class type entities (v0.7.3)

Previously, an NLang array was merely an "element type + a flag" attached form, not an independent type — the type system was untidy, and the classic covariance safety hole was wide open. v0.7.3 promoted arrays to first-class citizens of the type system, closing the static-typing safety gap.

For each element type, the new version generates a unique dedicated type token at compile time, shared across variable declarations, assignments, and parameter passing — type confusion is eliminated outright. The most crucial fix closes the array covariance hole: in the old days, `Base[] ba = da` — assigning a derived-class array into a base-class array — compiled and ran fine, letting derived objects silently occupy base-class slots and planting hidden type-safety landmines. That spelling is now a compile error; the risk is eliminated at the syntax level.

On the usability side, the bar for using arrays dropped sharply: foreach loops now recognize array expressions directly — container subscripts, method return values, directly initialized arrays, and more — without needing a local variable to receive them first; the code reads more simply and naturally.

## 3. The complete set of scalar primitive types (v0.7.5)

v0.7.5 is the key completion release for NLang's base type system, formally delivering all 12 scalar primitive types: byte, ubyte, short, ushort, int, uint, long, ulong, float, double, bool, and char — all governed by a single unified registry, making the type system regular and consistent.

To sharpen the rigor of static typing, several core syntax rules were tightened so that type errors surface at compile time:

- **Strict literal value ranges**: numeric literals match their type by value range automatically; oversized values default to long, and assignments beyond the variable's range fail outright (e.g. `byte b = 1000` does not compile), eliminating implicit numeric overflow.
- **Strict boolean checking**: all comparison operators and logical predicates must return bool; `if`, `while`, `&&`, `||` and the other logical contexts accept only pure boolean expressions. The old loosely typed `if (count)` is no longer accepted — you must write `if (count != 0)`, making the intent explicit.
- **Normalized float literals**: unsuffixed decimal literals are uniformly double; `1.5f` remains float — no implicit floating-point type confusion.
- **Unicode characters**: the char type maps natively to a Unicode code point, supports `\uXXXX` literals, and comes with byte access, code-point iteration, and character parsing — a natural fit for multilingual scenarios.
- **Controlled implicit conversion**: implicit conversions that lose precision emit a compile warning proactively, and can be turned off globally with `ncc --no-warn`; explicit `as` casts produce no warning — safety and flexibility both served.

The point of all this is not syntactic discipline for its own sake, but pulling the hazards that used to surface at runtime forward to the compile stage — putting the stability advantages of a statically typed language to real use.

## 4. End-to-end UTF-8, no mojibake (v0.7.6)

The most common pain of cross-platform scripting languages is encoding chaos: non-English systems, Chinese file paths, command-line arguments, and console output are all easy places for encoding to break. v0.7.6 wired UTF-8 through the entire chain, solving the mojibake problem at the root.

The four core command-line tools — ncc, nvm, ndb, ndisasm — now embed a UTF-8 manifest and switch the process and console to the UTF-8 code page at startup; no more manual `chcp 65001`. Chinese arguments, Chinese paths, and terminal output stay intact end to end.

The compiler also validates .n sources strictly as UTF-8: it recognizes and skips a UTF-8 BOM, rejects illegal bytes, gives a clear diagnostic for UTF-16-encoded files, and normalizes all line endings to LF, guaranteeing consistent cross-system builds.

Beyond that, this release improved the debugger's variable display: a local variable now appears only after execution has passed its declaration line — matching GDB and mainstream IDE conventions — so scope display is far more precise.

## 5. The new package management system (v0.8.0)

v0.8.0 is the milestone release for NLang's engineering workflow: package management, artifact packaging, and module linking were all rebuilt, replacing the older scattered module handling with a standardized project system.

### 1. Package definition rules

NLang redefined the core logic of packages: a single .n file is a package; no manual package declaration, and the package name is determined entirely by the file's path relative to the project search root. The rules are minimal and uniform:

```text
stdlib/io.n → package name io
-I rootdir/vendor/graphics.n → package name vendor.graphics
```

All code references and type references go through package-qualified names, so bare-name collisions are impossible. Within one build, duplicate package names are a compile error, with the conflicting paths called out. Meanwhile the old reserved system names — io, math, fs — are all released; projects can use those directory names freely.

### 2. Standardized artifacts

The old .nmod module format is retired, replaced by a unified artifact spec centered on "translation units":

- **Single-file compilation**: produces just one .ncu image for the entry unit — lightweight, nothing extraneous;
- **Project compilation**: automatically packs a .npkg program archive containing all compilation units, the entry record, and FNV-1a checksums, guaranteeing artifact integrity and consistency.

The core optimization: library code no longer gets baked into program artifacts — a program contains only its own units, drastically shrinking artifacts. Old v1.x image files are invalidated across the board, forcing a recompile to guarantee compatibility.

### 3. Dynamic linking at load time

The old versions relied on the compiler to merge all modules at build time; v0.8.0 moved module linking to the load stage. nvm, ncc, and ndb walk the search paths at startup, resolve all dependent units, verify versions and checksums, and then stitch the complete runtime module together in memory.

The standard library is fully adapted to this mechanism: it lives on the search path as stdlib.npkg, indistinguishable from any third-party library, and native functions support lazy DLL loading. Diagnostics were upgraded too: on load or link failure, the tool prints all missing modules and every directory searched, ending blind guessing; with `--verbose/-v`, it prints the full import search path — a big step up for troubleshooting.

## 6. Better interactive programs (v0.8.0)

NLang's IO used to be bare-bones — basic line reading only — which made smooth interactive programs hard to write. v0.8.0 delivered a complete IO method set and rebuilt the IDE terminal.

### 1. A complete IO system

Several groups of native IO methods were added, covering a full range of interactive scenarios:

- `io.write`: standard output without a newline — fits command-line prompt patterns;
- `io.eprint`: standard error output, purpose-built for exception reporting;
- `hasInput`, `readToken`, `readChar` and friends, plus wrappers for numeric and boolean reads, covering the full range of input needs.

Input semantics follow mainstream conventions: line reading returns an empty string at EOF; numeric and token reads throw IOException on failure; line reading and token reading can be mixed; and the semantics align with C++ cin, so developers need zero relearning.

### 2. The rebuilt IDE terminal

nide threw out the old run-output panel and replaced it with an embedded system terminal based on libvterm + PTY (ConPTY on Windows), natively supporting interactive runs and debug sessions. The same terminal serves both running and debugging, with live input, Ctrl+C interrupts, paste, scrollback history, and full UTF-8 for Chinese input and output.

Terminal ergonomics were upgraded as well: full support for Windows Terminal copy/paste shortcuts and the right-click menu; Ctrl+wheel zooms the terminal font, with the size persisted independently of the editor font. Debug sessions accept single-line input delivery and keep 50 lines of session history — interactive-program debugging is no longer constrained.

### 3. Console interaction

The nvm interactive console gained a smart prompt: when a program blocks waiting for input, a `>` prompt appears automatically, in line with mainstream REPLs such as Python and SQLite. Under pipes and redirection, byte-stream exactness is strictly preserved, so scripted automation is unaffected.

## 7. Other detail iterations

Beyond the headline upgrades, these releases carried a pile of detail work, further improving the developer experience and engineering stability:

- **Bilingual documentation (v0.7.0)**: the manual, README, and changelog went fully bilingual; nide supports switching UI language, so Chinese developers need no translation tools.
- **Tighter error checks**: assigning to a method-call result (`obj.f() = v`) is now an error, catching silently dead code that old versions accepted — fewer latent bugs.
- **Debugger normalization**: breakpoints, stack backtraces, and disassembly all use package-qualified names, giving precise debug info that fits multi-module projects.
- **IDE editing upgrades**: go-to-definition works via F12, F6, and Ctrl+click, with multi-level package-name resolution; import statements jump straight to source. Editor font size supports custom scaling with persistence.
- **Official examples**: a new library-development example, libdemo, walks through the full compile-import-link flow of a library, lowering the barrier to entry.
- **Documentation**: a new "Libraries and Integration" chapter, with the artifacts/modules/compilation tutorials fully rewritten — rounding out the documentation set.

## 8. Getting and updating

All NLang versions are open-source and published, with a Windows installer and a no-install zip ready to download:

- Repository: [https://github.com/dliting/nlang](https://github.com/dliting/nlang)
- Downloads: [https://github.com/dliting/nlang/releases](https://github.com/dliting/nlang/releases)

## 9. Summary

From v0.5.0 to v0.8.0, NLang's iteration logic is plain to see: solidify the underlying type system, standardize the engineering machinery, complete the interaction story, and polish the developer experience. NLang today is no longer just a scripting utility; it is steadily becoming a scripting solution with complete type safety, standardized package management, and smooth interactive debugging.
