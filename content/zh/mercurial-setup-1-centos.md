---
slug: mercurial-setup-1-centos
title: "Mercurial安装配置（1）—CentOS"
date: 2010-11-26
series: 软件工程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/6038211
  date: 2010-11-26
---
## 1、下载最新版源码

http://mercurial.selenic.com/downloads/

解压后，先看看 README。

## 2、编译

```bash
# make
```

报错：

```text
abort: couldn't generate documentation: docutils module is missing
```

这是缺少 docutils 模块，安装之：

```bash
yum install docutils
```

## 3、安装在缺省目录下（/usr/local）

```bash
# make install
```

## 4、测试

```bash
# hg debuginstall
```

提示没有用户名，这个是需要 hg 的提交用户。

源码中 contrib 文件夹下提供了一个 sample.hgrc，拷贝到 HOME 下修改：

```bash
# cp sample.hgrc ~/.hgrc
```

它类似于 ini 文件，修改 `[ui]` 下的 username 即可。

再次测试通过。

## 5、官方中文教程

http://mercurial.selenic.com/wiki/ChineseTutorial

(https://blog.csdn.net/DLite/article/details/6038211)
