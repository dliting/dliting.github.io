---
slug: batch-rename-bat-script
title: "批量修改文件名的bat批处理文件"
date: 2010-12-11
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/6069991
  date: 2010-12-11
---
在网友 http://blog.163.com/sycdc_j/blog/static/3234244220091199519207/ 的基础上，稍加修改的一个批量修改文件名的 bat 文件。

```text
@echo off

setlocal

set /p oldname=请输入老名字：
set /p newname=请输入新名字：
set /p wildcard=请输入文件名通配符列表（缺省为所有文件，即"*"）：

for /f "usebackq delims=" %%i in (`dir /s/b/a-d %wildcard%`) do (
    setlocal enabledelayedexpansion
    set var=%%~nxi
    set "var=!var:%oldname%=%newname%!"

    if not "%%~nxi"=="!var!" (echo 正在改名："%%i" =》 "!var!")
    echo %%i | find "mutiren.bat" >nul || ren "%%i" "!var!" >nul

    endlocal
)

endlocal
```

说明：

1. 本处理的功能是查找替换文件名。
2. 在 for 语句中使用到了变量延迟的语句 `setlocal enabledelayedexpansion` 和 `endlocal`。
3. `dir /s /b /a-d` 是列出当前目录及其子目录（`/s`）的文件（`/a-d`）的名称（`/b`），`/a-d` 是指文件属性非目录，即文件。
4. `|` 是用来传递参数的管道，`||` 则是当前面的句子执行失败后才执行。
5. `>nul`，成功的不提示。
6. multiren.bat 为本批处理的文件名，不会被修改。
7. 增加了输入文件名通配符过滤，例如 `*.c *.h`（输入不包括双引号）。
8. 开头的 `setlocal` 是将变量作用域限制在局部，以防修改外部全局变量造成混淆。

(https://blog.csdn.net/DLite/article/details/6069991)
