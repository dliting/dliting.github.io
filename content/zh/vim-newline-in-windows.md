---
slug: vim-newline-in-windows
title: "在Windows下使用vim输入换行符"
date: 2010-08-21
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/5828971
  date: 2010-08-21
---
在 vim 中输入换行符的传统方式是：`Ctrl+v+m`。其中，`Ctrl+v` 表示紧接着的输入是特殊字符，此处即输入特殊字符 `^M`，在 vi 中表示换行符。但 gvim 编辑器为了方便习惯 Windows 操作的用户，缺省设置把 `Ctrl+v` 映射为了粘贴操作，无法输入换行符。解决这个问题有几种办法。

1. 用 `Ctrl+q` 代替 `Ctrl+v`，输入换行符 `^M` 用 `Ctrl+q+m`。

2. 修改 vim 的 Windows 操作配置文件"mswin.vim"，把下面的映射行注释掉（用双引号）：

```text
map <C-V>        "+g
```

3. 为防止 vim 中再出现类似的冲突，彻底的方法是修改启动 vim 的配置文件"_vimrc"，注释掉下面这行：

```text
behave mswin
```

(https://blog.csdn.net/DLite/article/details/5828971)
