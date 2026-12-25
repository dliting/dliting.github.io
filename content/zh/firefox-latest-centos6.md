---
slug: firefox-latest-centos6
title: "在CENTOS 6 中安装最新版的firefox"
date: 2012-09-24
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/8014444
  date: 2012-09-24
---
在 CentOS 6 中安装最新版的 Firefox，只需要两步。

## 1、安装 remi 源

```bash
rpm -Uvh http://rpms.famillecollet.com/enterprise/remi-release-6.rpm
```

## 2、更新或安装 Firefox

更新：

```bash
yum --enablerepo=remi update firefox
```

安装：

```bash
yum --enablerepo=remi install firefox
```

(https://blog.csdn.net/DLite/article/details/8014444)
