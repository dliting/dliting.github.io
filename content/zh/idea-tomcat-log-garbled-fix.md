---
slug: idea-tomcat-log-garbled-fix
title: "IDEA中Tomcat日志乱码问题解决"
date: 2021-08-03
series: Java编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/119343996
  date: 2021-08-03
---
以前一直使用 Eclipse，现在试用 IDEA，遇到一些坑，通过网上的答案基本都解决了，但有些答案不好，比如这个问题。

## 1、原因分析

Tomcat 运行 Java Web 程序，在 IDEA 控制台中输出显示，我们一般都用 UTF-8 编码。

从 Java 源码到 IDEA 控制台，大致分为几个阶段：

1. **源码**：即 `*.java` 源文件，是纯文本文件。编码方式在 IDEA 的 `Settings > Editor > File Encodings` 中设置。

2. **编译器**：将源码编译成 `*.class` 文件。调用 JDK 的 javac 编译器实现，通常可以使用下述命令指定编码：

```bash
javac -encoding utf-8 xxxx.java
```

通常 IDE 会根据源文件格式设置。编译以后的 Java 类文件，内部统一用 UTF-16 编码。

3. **运行环境**：即通过 Java 运行环境运行编译后的 Java 程序。这里涉及的主要是命令行输出，Java 程序运行时，会根据输出环境，将内部的 UTF-16 编码转换成相应编码。写入日志会调用系统标准输出，默认使用的是系统默认编码，中文 Windows 10 一般是 GBK（即 cp936），可以通过 `chcp` 命令查看。

4. **Tomcat 日志输出程序**，一般调用系统的标准输出。Tomcat 本身的日志输出，通过 `%TOMCAT_HOME%/conf/logging.properties` 文件来配置，一般缺省是 UTF-8。

5. **IDEA 的控制台输出**。Tomcat 日志会被重定向到 IDEA 的控制台输出。IDEA 的控制台编码，在 `Settings > Editor > General > Console` 中设置，一般默认是系统编码，即 GBK。

通常日志输出乱码，必然是上述步骤某处的编码不一致。

## 2、解决办法

就我遇到的问题来说，把 IDEA 中 `Settings > Editor > General > Console` 的编码设为 UTF-8 即可。

(https://blog.csdn.net/DLite/article/details/119343996)
