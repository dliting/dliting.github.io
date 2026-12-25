---
slug: gcc-451-build-centos55-fix
title: "解决CentOS 5.5下编译gcc 4.5.1问题"
date: 2010-09-02
series: C/C++编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/5857854
  date: 2010-09-02
---
首先说明一下，我的系统是 AMD CPU，安装的操作系统是 CentOS 5.5 64bit。

下载 gcc 源码，执行 configure 之后，提示需要以下依赖包：

```text
gcc configure: error: Building GCC requires GMP 4.2+, MPFR 2.3.1+ and MPC 0.8.0+
```

接着下载上述依赖包的源码：

- gmp 4.3.2
- mpfr 2.4.2
- mpc 0.8.1

前两个编译和安装没有问题，mpc 0.8.1 提示错误：

```text
libmpfr.a(exceptions.o): relocation R_X86_64_32 against `a local symbol' can not be used when making a shared object; recompile with -fPIC
```

这说明导出链接为共享库时符号冲突，给 configure 加上参数：

```bash
configure --enable-shared=no
```

编译为静态库，重新编译成功。

然后再编译 gcc，configure 时加上参数：

```bash
configure --with-mpfr-lib=库安装路径
```

编译成功。

另，要进行多核并行编译，可以给 make 加上参数 `-jN`：

```bash
make -jN
```

其中，N = CPU core + 1。

(https://blog.csdn.net/DLite/article/details/5857854)
