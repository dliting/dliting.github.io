---
slug: docker-remove-containers-by-image
title: "Windows下Docker删除指定镜像的容器"
date: 2023-05-13
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/130663372
  date: 2023-05-13
---
在 Windows PowerShell 中，您可以使用以下命令来删除所有使用指定镜像（如 setwater_scada）创建的 Docker 容器，包括已停止的：

```bash
docker rm -f $(docker ps -a -q --filter ancestor=my_container)
```

但是，在 Windows 命令提示符（CMD）中，您需要使用以下命令：

```bat
FOR /f "tokens=*" %i IN ('docker ps -a --format "{{.ID}} {{.Image}}" ^| findstr /R /C:"my_container$"' ) DO docker rm -f %i
```

(https://blog.csdn.net/DLite/article/details/130663372)
