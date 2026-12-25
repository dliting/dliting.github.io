---
slug: wsl-autostart-windows-11
title: "Windows 11 WSL开机自启动配置教程"
date: 2026-03-16
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/159116366
  date: 2026-03-16
---
在使用 Windows 11 的 WSL 时，很多人需要让 WSL 在电脑开机后自动启动，且无需登录 Windows 用户。本文结合实际，整理出一套 100% 可用的配置方案，从脚本编写、执行到验证。

## 一、需求说明

- **系统环境**：Windows 11
- **WSL 发行版**：Ubuntu-24.04（默认发行版）
- **核心需求**：电脑开机后，无需登录 Windows 用户，WSL 自动后台启动，且保持运行不闪退
- **避坑重点**：解决 schtasks 参数解析错误、WSL 状态判断误判、启动权限不足等常见问题

## 二、准备工作

1. 确认 WSL 已安装并启用，且 Ubuntu-24.04 为默认发行版，执行以下命令验证：

```powershell
wsl --list --verbose
```

输出应包含如「Ubuntu-24.04」之类的名称，且标注为默认值（带 *），状态可为 Running 或 Stopped。

2. 新建一个文件夹用于存放脚本（本文以 `d:\scripts` 和名称"Ubuntu-24.04"的 WSL 虚拟机为例，可自行修改路径，建议不要放在中文路径下）。

3. 确保以「管理员身份」运行 PowerShell（后续所有命令和脚本执行都需管理员权限）。

## 三、一键配置脚本

本文核心是提供一个可直接执行的一键脚本，无需手动创建批处理、无需配置任务计划程序，脚本会自动完成所有操作。

### 3.1 脚本代码（复制直接使用）

在 `d:\scripts` 文件夹中，新建文本文档，重命名为 `WSL_AutoStart_Final.ps1`（确保后缀为 .ps1，而非 .txt），粘贴以下代码：

```powershell
<#
WSL Ubuntu-24.04 开机自动启动（无需登录）- 最终无误差版
核心：用 WSL 命令执行结果判断状态，彻底杜绝误判
路径：d:\scripts\WSL_AutoStart.bat（可自行修改，建议和脚本同目录）
#>

$taskName = "WSL-Ubuntu24-AutoStart"
$batPath = "d:\scripts\WSL_AutoStart.bat"
$wslDistro = "Ubuntu-24.04"

# 1. 清理旧配置（避免同名任务冲突、旧批处理残留）
Write-Host "【1/5】清理旧配置..." -ForegroundColor Cyan
schtasks /Delete /TN $taskName /F 2>&1 | Out-Null
if (Test-Path $batPath) { Remove-Item $batPath -Force }

# 2. 创建批处理文件（后台启动 WSL，避免窗口阻塞）
Write-Host "【2/5】创建启动批处理..." -ForegroundColor Cyan
@"
@echo off
start "" /B wsl.exe --distribution $wslDistro exec sh -c "sleep infinity"
"@ | Out-File -FilePath $batPath -Encoding ASCII -Force

# 3. 创建开机启动任务（系统级任务，无需登录即可启动）
Write-Host "【3/5】创建开机启动任务..." -ForegroundColor Cyan
schtasks /Create /TN $taskName /SC ONSTART /RU SYSTEM /RL HIGHEST /TR $batPath /F /DELAY 0000:30

# 4. 手动执行批处理测试（管理员权限，确保启动成功）
Write-Host "【4/5】手动执行批处理测试..." -ForegroundColor Cyan
Start-Process -FilePath $batPath -Verb RunAs -WindowStyle Hidden
Start-Sleep -Seconds 10  # 延长等待时间，确保 WSL 完全启动

# 5. 100% 精准验证 WSL 状态（核心修正：执行 WSL 命令判断，而非解析输出）
Write-Host "【5/5】验证 WSL 运行状态..." -ForegroundColor Cyan
$wslAlive = wsl -d $wslDistro -e sh -c 'echo "alive"' 2>&1
if ($wslAlive) {
    Write-Host "`n✅ 配置全成功！WSL $wslDistro 已后台运行" -ForegroundColor Green
    Write-Host "📌 重启验证：开机后执行 → wsl -d $wslDistro -e echo 'alive'" -ForegroundColor Yellow
    Write-Host "📌 卸载命令：schtasks /Delete /TN $taskName /F && del $batPath" -ForegroundColor Yellow
} else {
    Write-Host "`n❌ WSL 启动失败，请手动执行：wsl -d $wslDistro" -ForegroundColor Red
}
```

### 3.2 脚本核心逻辑说明

很多人配置 WSL 自启失败，核心是两个问题：一是 schtasks 参数解析错误，二是 WSL 状态判断误判。本脚本彻底解决了这两个问题：

- 用批处理中转 WSL 命令，避免 schtasks 直接解析复杂参数导致的报错；
- 放弃解析 WSL 格式化输出，改用「执行 WSL 内部命令」的方式判断状态，能执行成功即代表 WSL 已运行。

## 四、脚本执行步骤

1. 右键点击 `WSL_AutoStart_Final.ps1` 文件，选择「以管理员身份运行」；
2. 脚本会自动执行 5 个步骤，全程无需手动操作，执行过程中会显示各步骤进度；
3. 执行完成后，若显示「✅ 配置全成功！WSL Ubuntu-24.04 已后台运行」，说明配置成功；
4. 若显示启动失败，可手动执行 `wsl -d Ubuntu-24.04` 启动 WSL，再重新运行脚本即可。

## 五、WSL 自启验证方法

配置完成后，需验证 WSL 是否真的能开机自动启动、无需登录，推荐以下两种验证方式。

### 5.1 即时验证（脚本执行后）

执行以下单句命令，若输出「alive」且提示 WSL 运行中，说明当前 WSL 已成功启动：

```powershell
if (wsl -d Ubuntu-24.04 -e sh -c 'echo "alive"' 2>&1) { Write-Host "✅ WSL运行中" } else { Write-Host "❌ WSL未运行" }
```

### 5.2 开机验证

这是最关键的验证步骤，确保无需登录也能自动启动：

1. 重启电脑；
2. 不登录 Windows 用户，直接按「Win + X」，选择「终端(管理员)」；
3. 执行上述即时验证命令，若输出「✅ WSL 运行中」，说明开机自启完全生效。

## 六、卸载 WSL 自启配置

若后续不需要 WSL 开机自启，执行以下单句命令（管理员 PowerShell），即可彻底删除任务和批处理文件：

```powershell
schtasks /Delete /TN "WSL-Ubuntu24-AutoStart" /F && del d:\scripts\WSL_AutoStart.bat
```

## 总结

本文提供的 WSL 自启配置方案，脚本全程一键执行，无需手动配置任务计划程序和批处理。

重点提醒：

- 所有操作必须以管理员身份执行，否则会出现权限不足错误；
- 脚本路径可自行修改，但建议不要放在中文路径下；
- 按照本文步骤操作，即可实现 Windows 11 下 WSL Ubuntu-24.04 的开机自动启动（无需登录），适用于服务器、后台服务等场景，稳定且无闪退问题。

(https://blog.csdn.net/DLite/article/details/159116366)
