---
slug: gnome-cli-file-browser
title: "GNOME命令行下操作文件浏览器"
date: 2010-08-22
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/5829783
  date: 2010-08-22
---
在 Windows 中用命令行窗口操作时，有时要切换到资源管理器并指向当前路径，用简单的命令 `start .` 就可以实现。在 GNOME 的桌面环境下一般用 Nautilus 作为文件浏览器，今天试了一下，实现上述功能可以用以下命令：

```bash
nautilus --browser $PWD
```

也可以用更简单的：

```bash
nautilus --browser .
```

如果不加 `--browser` 选项，左侧的导航树和部分菜单项不会显示。

(https://blog.csdn.net/DLite/article/details/5829783)
