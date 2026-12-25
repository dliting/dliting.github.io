---
slug: docker-host-ip-from-container
title: "从Docker容器内部访问宿主的IP地址"
date: 2024-03-15
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/136751558
  date: 2024-03-15
---
从 Docker 容器内部访问宿主机 IP 地址的几种方法，推荐第 2 种。

## 1、使用宿主网络模式

在运行容器时，可以使用 `--network=host` 选项，这将使得容器共享宿主的网络命名空间，容器内部可以直接访问宿主的 IP 地址。

```bash
docker run --network=host your_image_name
```

## 2、使用特殊的宿主地址

在 Linux 系统中，可以使用特殊的 IP 地址 `172.17.0.1` 来代表宿主，这个 IP 地址通常用于 Docker 默认的网络桥接模式中。

## 3、挂载宿主的网络命名空间

可以手动挂载宿主的网络命名空间到容器内部。这种方法比较复杂，但是也是可行的，可以使用 nsenter 命令来实现。

首先，需要获取宿主的网络命名空间 ID：

```bash
sudo docker inspect --format '{{ .State.Pid }}' <container_id_or_name>
```

然后，使用 nsenter 命令将容器加入到宿主的网络命名空间中：

```bash
sudo nsenter --target <host_pid> --net <your_command>
```

这样，就可以在容器内部直接访问宿主的网络。

## 4、连接到主机网络

Docker 提供了一个主机网络，让容器可以共享主机的网络堆栈。这种方法意味着容器内的本地主机解析为物理主机，而不是容器本身。通过添加 `--network=host` 标志与主机网络一起启动容器：

```bash
docker run -d --network=host my-container:latest
```

(https://blog.csdn.net/DLite/article/details/136751558)
