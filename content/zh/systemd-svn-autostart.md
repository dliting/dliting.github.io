---
slug: systemd-svn-autostart
title: "使用systemd配置SVN服务器自动启动"
date: 2016-03-22
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/50956190
  date: 2016-03-22
---
使用 systemd 配置 SVN 服务器开机自动启动，步骤比较简单。步骤如下：

## 1）创建服务单元文件

在 `/etc/systemd/system/` 目录创建单元文件，并且保证只能被 root 用户编辑：

```bash
touch /etc/systemd/system/svn.service
chmod 664 /etc/systemd/system/svn.service
```

其中，"svn.service" 是我们自定义的服务单元文件名称，可以根据情况修改，下同。

## 2）添加服务配置

打开 svn.service 文件，添加服务配置：

```ini
[Unit]
Description=Subversion Server
[Service]
Type=forking
ExecStart=/usr/bin/svnserve -d -r /opt/svndata
ExecStop=/usr/bin/killall svnserve
Restart=always
[Install]
WantedBy=default.target
```

其中，"/opt/svndata" 是 SVN 仓库的根路径，请根据情况修改。

## 3）通知 systemd 有新服务添加

```bash
systemctl daemon-reload
```

## 4）启动和停止 SVN 服务

```bash
systemctl start svn.service
systemctl stop svn.service
```

用于测试刚才创建的服务单元是否工作正常。

## 5）配置开机自动启动

```bash
systemctl enable svn.service
```

## 其他常用查询

列出 systemd 管理的所有服务状态：

```bash
systemctl list-units --type service --all
```

检查 SVN 服务运作状态：

```bash
systemctl status svn.service
```

(https://blog.csdn.net/DLite/article/details/50956190)
