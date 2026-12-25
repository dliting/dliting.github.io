---
slug: centos8-broadcom-wifi
title: "CentOS8 Broadcom无线网卡配置"
date: 2020-06-18
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/106836076
  date: 2020-06-18
---
查看网卡型号等硬件信息：

```bash
lspci | grep -i wireless
```

我的网卡信息如下：

```text
2:00.0 Network controller: Broadcom Inc. and subsidiaries BCM4352 802.11ac Wireless Network Adapter (rev 03)
```

因为现在有了 akmod，所以这个驱动不需要手工编译配置了，只需下载并安装驱动：

```bash
dnf install https://download1.rpmfusion.org/free/el/rpmfusion-free-release-8.noarch.rpm
dnf install https://download1.rpmfusion.org/nonfree/el/rpmfusion-nonfree-release-8.noarch.rpm
dnf install akmod-wl
```

重启：

```bash
reboot
```

然后查看是否加载内核驱动成功：

```bash
lsmod | grep -i wl
```

如果没有加载成功，有可能是缺少数字签名造成的，一种解决办法是在 BIOS 里把 Secure Boot 禁用。

如果一切正常，最后在系统设置界面就可以连接 WiFi 了。

参考：[Red Hat 讨论区](https://access.redhat.com/discussions/4058171)

(https://blog.csdn.net/DLite/article/details/106836076)
