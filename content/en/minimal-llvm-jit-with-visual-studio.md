---
slug: minimal-llvm-jit-with-visual-studio
title: "Building a Minimal LLVM JIT Program with Visual Studio"
date: 2014-01-11
series: Compilers
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/18142645
  date: 2014-01-11
translated: 2026-12-23
---

For work reasons I started looking into LLVM in the last couple of days. The official LLVM materials lean heavily on CMake and say little about building VC++ projects directly, so I tried writing the simplest possible LLVM JIT example in VC from scratch. Here are the steps.

## 1. Install and configure LLVM

Download and build LLVM with VS, following the [official LLVM Visual Studio build guide](http://llvm.org/docs/GettingStartedVS.html).

## 2. Create and configure the project

1. In VS, create an empty C++ project and add a main.cpp file for the code below.

Include directories:

```text
$LLVM\include
```

Library directories:

```text
$LLVM\lib
```

3. In the project properties, add these C++ preprocessor macros:

```text
_SCL_SECURE_NO_WARNINGS
_CRT_SECURE_NO_WARNINGS
```

4. In the linker properties, add the following libraries:

```text
LLVMJIT.lib
LLVMX86CodeGen.lib
LLVMExecutionEngine.lib
LLVMAsmPrinter.lib
LLVMSelectionDAG.lib
LLVMX86Desc.lib
LLVMMCParser.lib
LLVMCodeGen.lib
LLVMX86AsmPrinter.lib
LLVMX86Info.lib
LLVMScalarOpts.lib
LLVMX86Utils.lib
LLVMInstCombine.lib
LLVMTransformUtils.lib
LLVMipa.lib
LLVMAnalysis.lib
LLVMTarget.lib
LLVMCore.lib
LLVMMC.lib
LLVMObject.lib
LLVMSupport.lib
```

The JIT configuration depends on the CPU and the operating system; the exact set of libraries to link differs across platforms.

5. Disable these warnings in VS:

```text
4244;4800
```

The program below implements the addition of two floating-point numbers with LLVM IR instructions, executed by the JIT:

```cpp
#include <llvm/ExecutionEngine/ExecutionEngine.h>
#include <llvm/IR/Module.h>
#include <llvm/IR/Constants.h>
#include <llvm/IR/Function.h>
#include <llvm/IR/DerivedTypes.h>
#include <llvm/IR/Type.h>
#include <llvm/IR/LLVMContext.h>
#include <llvm/IR/IRBuilder.h>
#include <llvm/Analysis/Verifier.h>
#include <llvm/Support/TargetSelect.h>
#include <llvm/ExecutionEngine/JIT.h>
#include <iostream>
#include <vector>

int CalcSum(double nArg1, double nArg2)
{
    using namespace llvm;
    InitializeNativeTarget();
    LLVMContext &context = getGlobalContext();
    Module module("my module", context);

    // Create the JIT.  This takes ownership of the module.
    std::string sError;
    ExecutionEngine *pExecutor =
        EngineBuilder(&module).setErrorStr(&sError).create();
    if (!pExecutor) {
        fprintf(stderr, "Creating ExecutionEngine error: %s\n", sError.c_str());
        exit(EINVAL);
    }

    IRBuilder<> builder(context);

    // Create a function type without params.
    std::vector<Type*> args;
    FunctionType *pFuncType = FunctionType::get(
        Type::getDoubleTy(context), args, false);

    // Create a function with external linkage.
    Function *pFunc = Function::Create(
        pFuncType, Function::ExternalLinkage, "Foo", &module);

    // Create the entry basic block.
    BasicBlock *pBlock = BasicBlock::Create(context, "entry", pFunc);
    builder.SetInsertPoint(pBlock);

    // Generate the codes: nArg1 + nArg2.
    Value *pV1 = ConstantFP::get(context, APFloat(nArg1));
    Value *pV2 = ConstantFP::get(context, APFloat(nArg2));
    Value *pRetVal = builder.CreateFAdd(pV1, pV2, "addtmp");
    if (!pRetVal) {
        // Error reading body, remove function.
        pFunc->eraseFromParent();
        std::cerr << "Reading function body error.\n";
        return ENOENT;
    }

    // Finish off the function.
    builder.CreateRet(pRetVal);

    // Validate the generated code, checking for consistency.
    verifyFunction(*pFunc);

    pFunc->dump();

    // JIT the function, returning a function pointer.
    void *pJITFunc = pExecutor->getPointerToFunction(pFunc);

    // Cast it to the right type (takes no arguments, returns a double) so we
    // can call it as a native function.
    double (*pf)() = (double (*)())(intptr_t)pJITFunc;
    fprintf(stderr, "Evaluated: %f + %f = %f\n", nArg1, nArg2, pf());

    return 0;
}

int main()
{
    return CalcSum(100, 200);
}
```

## 4. Notes

1. You must include the following header:

```cpp
#include <llvm/ExecutionEngine/JIT.h>
```

2. For an official example of configuring an LLVM project with automake, see the [LLVM project guide](http://llvm.org/docs/Projects.html).

3. In the program above:

```cpp
pFunc->dump();
```

prints the LLVM IR instructions. The output looks like this:

```text
define double @Foo() {
entry:
  ret double 3.000000e+02
}
Evaluated: 100.000000 + 200.000000 = 300.000000
```

The last line is the result of running the JIT'd instructions. Note that by default, LLVM constant-folds the intermediate instructions before printing them.

4. The additional compile and link options for the VC project can also be generated with the llvm-config command:

```bash
llvm-config --cppflags --ldflags --libs core support
```
