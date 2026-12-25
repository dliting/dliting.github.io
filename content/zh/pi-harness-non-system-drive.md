---
slug: pi-harness-non-system-drive
title: "Windows 非系统盘安装Pi Harness"
date: 2026-10-24
series: 人工智能
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/168976659
  date: 2026-10-24
---
Pi 是 pi.dev 推出的 AI Coding Agent Harness，默认会把 CLI、缓存、Harness 包、会话数据全部放在 C 盘用户目录。本文实现：把整套程序和数据迁移到 D 盘（或其他数据盘），避免占用系统盘，机器上已经预先装好 Node.js + npm。

## 一、原理说明

Pi 分为两块数据，分开控制位置：

- **Pi CLI 本体**：属于 npm 全局包，由 npm 的 prefix 配置控制安装位置（pi.cmd、依赖包）。
- **Agent 运行数据目录**：存放 harness 包、会话记录、配置文件、API Key、缓存、自动下载的 fd/ripgrep，由环境变量 `PI_CODING_AGENT_DIR` 控制；不配置时默认 `C:\Users\<用户名>\.pi\agent`。

**重点**：两个目录是独立的，只改 npm prefix 只能移动程序，数据缓存依然会写 C 盘，必须同时配置 `PI_CODING_AGENT_DIR`。

## 二、前置条件

- Windows 10 / Windows 11
- 已经安装 Node.js + npm，可以执行 `npm -v` 验证
- 可选：winget（Windows 自带包管理器，用来自动安装 fd、ripgrep，解决 Pi 启动时下载超时）
- 权限：普通用户权限即可，不需要管理员

## 三、方案：一键 PowerShell 脚本安装（推荐）

脚本特性：

- 交互输入自定义路径，支持直接回车使用默认值
- 自动设置 npm global prefix
- 持久化写入用户环境变量 `PI_CODING_AGENT_DIR`
- 自动把 CLI 目录加入用户 PATH
- 自动检测 winget，存在则静默安装 fd、ripgrep（避免启动超时）
- 纯英文脚本，无中文乱码问题

新建记事本，粘贴下面代码，另存为 `install-pi.ps1`，编码选择 UTF-8：

```powershell
<#
.SYNOPSIS
Install Pi (pi.dev harness) to non-system disk, support custom path input
#>

Write-Host "===== Pi (pi.dev) Custom Install Script =====" -ForegroundColor Cyan
Write-Host "Info:"
Write-Host "  - CLI: npm global directory"
Write-Host "  - Agent data: harness packages, sessions, cache, config"
Write-Host "  - Will set user env, add PATH, install fd and ripgrep`n"

# Input path with default
$defaultNpmPrefix = "d:\tools\pi"
$inputNpmPrefix = Read-Host -Prompt "Enter pi CLI install path [default: $defaultNpmPrefix]"
if ([string]::IsNullOrWhiteSpace($inputNpmPrefix)) {
    $NpmGlobalPrefix = $defaultNpmPrefix
} else {
    $NpmGlobalPrefix = $inputNpmPrefix.Trim()
}

$defaultAgentDir = "d:\tools\pi\agent"
$inputAgentDir = Read-Host -Prompt "Enter pi Agent data path [default: $defaultAgentDir]"
if ([string]::IsNullOrWhiteSpace($inputAgentDir)) {
    $PiAgentDir = $defaultAgentDir
} else {
    $PiAgentDir = $inputAgentDir.Trim()
}

Write-Host "`nConfirm settings:"
Write-Host "  CLI Path:        $NpmGlobalPrefix"
Write-Host "  Agent Data Path: $PiAgentDir"
$confirm = Read-Host -Prompt "Continue? (Y/n)"
if ($confirm -notin @("Y","y","","yes")) {
    Write-Host "Cancelled." -ForegroundColor Yellow
    exit 0
}

# Create folders
Write-Host "`n[1] Create directories" -ForegroundColor Cyan
New-Item -ItemType Directory -Path $NpmGlobalPrefix -Force | Out-Null
New-Item -ItemType Directory -Path $PiAgentDir -Force | Out-Null
Write-Host "[+] Directories ready" -ForegroundColor Green

# Set npm global prefix
Write-Host "`n[2] Set npm global prefix" -ForegroundColor Cyan
npm config set prefix "$NpmGlobalPrefix"

# Persist PI_CODING_AGENT_DIR user env variable
Write-Host "`n[3] Set PI_CODING_AGENT_DIR environment variable" -ForegroundColor Cyan
[Environment]::SetEnvironmentVariable("PI_CODING_AGENT_DIR", "$PiAgentDir", "User")

# Add to PATH
$userPath = [Environment]::GetEnvironmentVariable("PATH", "User")
if ($userPath -notmatch [regex]::Escape($NpmGlobalPrefix)) {
    $newPath = "$userPath;$NpmGlobalPrefix"
    [Environment]::SetEnvironmentVariable("PATH", $newPath, "User")
    Write-Host "[+] Added to user PATH" -ForegroundColor Green
} else {
    Write-Host "[=] Path already in PATH, skip"
}

# Install fd and ripgrep via winget
Write-Host "`n[4] Try install fd and ripgrep" -ForegroundColor Cyan
if (Get-Command winget -ErrorAction SilentlyContinue) {
    winget install --id BurntSushi.ripgrep.MSVC --silent --accept-package-agreements --accept-source-agreements
    winget install --id sharkdp.fd --silent --accept-package-agreements --accept-source-agreements
} else {
    Write-Host "[!] winget not found, skip fd/ripgrep install" -ForegroundColor Yellow
}

# Install pi
Write-Host "`n[5] Install @earendil-works/pi-coding-agent" -ForegroundColor Cyan
npm install -g --ignore-scripts @earendil-works/pi-coding-agent

Write-Host "`n✅ Script finished!" -ForegroundColor Green
Write-Host "-----------------------------------------"
Write-Host "CLI Path:        $NpmGlobalPrefix"
Write-Host "Agent Data Path: $PiAgentDir"
Write-Host "-----------------------------------------"
Write-Host "⚠️ Important: Close ALL PowerShell windows and open new terminal!"
Write-Host "Verify commands:"
Write-Host '    $env:PI_CODING_AGENT_DIR'
Write-Host '    where.exe pi'
Write-Host '    rg --version'
Write-Host '    fd --version'
Write-Host "`n"
```

## 四、运行脚本（解决 PowerShell 执行策略限制）

Windows 默认策略禁止直接运行 ps1，两种方式任选其一：

**方式 1：临时绕过（单次生效，推荐实验机器）**

```powershell
PowerShell -ExecutionPolicy Bypass -File C:\scripts\install-pi.ps1
```

**方式 2：永久放开当前用户脚本执行权限（常用）**

```powershell
Set-ExecutionPolicy RemoteSigned -Scope CurrentUser
```

输入 Y 确认，之后就可以直接 `.\install-pi.ps1`。

运行脚本后：

- 输入 CLI 目录，直接回车默认 `d:\tools\pi`
- 输入数据目录，直接回车默认 `d:\tools\pi\agent`
- 确认 Y 开始自动安装

## 五、安装完成验证（必须新开 PowerShell）

环境变量在旧终端不会自动刷新，一定要全部关闭重开！

```powershell
# 检查 Agent 数据目录是否生效，应输出你设置的路径
$env:PI_CODING_AGENT_DIR

# 检查 pi 命令位置，应该指向 D 盘
where.exe pi

# 检查 fd、ripgrep 是否安装成功
rg --version
fd --version
```

验证成功后，执行 `pi` 启动。

补充：`pi install -l` 为项目本地安装，harness 包会放到当前项目 `.pi`，不受全局 `PI_CODING_AGENT_DIR` 控制。

## 六、卸载清理脚本（uninstall-pi.ps1）

```powershell
Write-Host "Uninstall Pi and clean env" -ForegroundColor Cyan
npm uninstall -g @earendil-works/pi-coding-agent
[Environment]::SetEnvironmentVariable("PI_CODING_AGENT_DIR", $null, "User")
Write-Host "✅ Clean done. Please manually delete your pi folders."
```

执行卸载脚本后，手动删除 `d:\tools\pi`、`d:\tools\pi\agent` 文件夹即可。

## 七、常见坑汇总

- **脚本报解析乱码**：保存时编码不是 UTF-8，记事本另存时选择 UTF-8。
- **fd / ripgrep timeout**：winget 不存在，脚本自动跳过；Pi 主体可用，只是文件检索变慢。
- **`$env:PI_CODING_AGENT_DIR` 为空**：没有重启终端，或者环境变量写到系统变量而不是用户变量。
- **找不到 pi 命令**：PATH 没有刷新，确认脚本输出提示，新开终端。
- **不要混淆**：`PI_NPM_INSTALL_PREFIX` 是官方 install.ps1 脚本专用变量，手动 npm install 模式下无效，改用 `npm config set prefix`。

## 八、手动分步方案（不想用脚本时）

```powershell
# 1. 设置 npm 全局目录
npm config set prefix "d:\tools\pi"
# 2. 系统环境变量新增用户变量 PI_CODING_AGENT_DIR = d:\tools\pi\agent
# 3. 把 d:\tools\pi 添加到用户 PATH
# 4. 安装
npm install -g --ignore-scripts @earendil-works/pi-coding-agent
```

(https://blog.csdn.net/DLite/article/details/168976659)
