---
slug: ace-hostname-bug-linux
title: "linux下用ACE获取主机名一个Bug"
date: 2010-09-12
series: C/C++编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/5879843
  date: 2010-09-12
---
在 Linux 2.6 下使用 ACE 根据地址解析主机名的时候，发现一个 BUG。

解析用的 ACE 函数是 `ACE_INET_Addr::get_host_name`，查看源码发现，这个函数最终调用了 glibc2 中的 `gethostbyaddr_r` 函数。在 OS_NS_netdb.inl 文件中 128～141 行是相关实现（原文此处为源码截图，现已失效）。

上面的问题在于，`gethostbyaddr_r` 这个函数出错时，返回值也可能为 0。所以，根据返回值为 0 判断成功是不对的。判断是否执行成功，需要判断错误号 `*h_errnop` 的值是否为 0。

例如，我测试执行的时候，就发现 `*h_errnop == 1`（即 `HOST_NOT_FOUND`）、返回值 = 0 的情况。

不过，这个问题最终根源更可能是 glibc2 的实现错误。因为，在 Linux 文档中，虽然没有找到关于 `gethostbyaddr_r` 返回值的表述，但有关于 `gethostbyname_r` 和 `gethostbyname2_r` 的返回值描述，其中提到："These return 0 on success and non-zero on error."（成功返回 0，出错返回非 0。）

而且，从这个函数设计的角度来说，出错时返回值也不应该为 0。

先记下来再说。

---

补充：

又查看了 glibc2.1.12 的源码，调用路径为：

```text
__gethostbyaddr_r --> __gethostbyaddr2_r --> __nss_hostname_digits_dots
```

当 `*h_errnop == HOST_NOT_FOUND` 时，返回值为 `errno`，但此时 `*h_errnop != errno`，因此 BUG 应该在这里。

注：`h_errnop` 是为了函数可重入而引入、用来代替 `errno` 的。

(https://blog.csdn.net/DLite/article/details/5879843)
