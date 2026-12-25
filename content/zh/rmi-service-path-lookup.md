---
slug: rmi-service-path-lookup
title: "解决RMI服务路径查找问题"
date: 2009-03-02
series: Java编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/3949612
  date: 2009-03-02
---
在尝试写RMI程序时，如果没有指定RMI的Codebase，程序执行注册的 bind 或 rebind 方法时，会报 ClassNotFoundException 错。

假设要运行程序为"example.hello.Server"，解决方法如下：

```bash
java -classpath classDir -Djava.rmi.server.codebase=file:classDir/ example.hello.Server
```

例如，使用Windows操作系统，要运行的类文件放在"e:/test/"目录，写法如下：

```bash
java -classpath "e:/test/" -Djava.rmi.server.codebase=file:///e:/test/ example.hello.Server
```

注意：codebase 路径必需以"/"结尾。

参考：[Dynamic code downloading using Java RMI](http://java.sun.com/j2se/1.5.0/docs/guide/rmi/codebase.html)

(https://blog.csdn.net/DLite/article/details/3949612)
