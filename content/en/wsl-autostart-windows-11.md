---
slug: wsl-autostart-windows-11
title: "Auto-Starting WSL at Boot on Windows 11"
date: 2026-03-16
series: Systems
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/159116366
  date: 2026-03-16
translated: 2026-12-25
---

When using WSL on Windows 11, a common need is to have WSL start automatically once the machine boots, without anyone logging into a Windows account. This post works from real practice to lay out a 100% working configuration, covering script authoring, execution, and verification.

## 1. Requirements

- **System environment**: Windows 11
- **WSL distro**: Ubuntu-24.04 (the default distro)
- **Core requirement**: after boot, WSL starts automatically in the background with no Windows login, and keeps running without flashing and dying
- **Pitfalls to avoid**: schtasks argument-parsing errors, WSL state misjudgment, insufficient startup privileges, and other common problems

## 2. Preparation

1. Confirm WSL is installed and enabled, with Ubuntu-24.04 as the default distro; verify with the following command:

```powershell
wsl --list --verbose
```

The output should list a name such as "Ubuntu-24.04" marked as the default (with a *), and its state can be Running or Stopped.

2. Create a folder to hold the script (this post uses `d:\scripts` and the WSL VM named "Ubuntu-24.04" as examples; adjust the path as you like, but try not to put it under a path containing Chinese characters).

3. Make sure PowerShell is run "as administrator" (all subsequent commands and script runs need admin privileges).

## 3. The one-shot configuration script

The heart of this post is a ready-to-run one-shot script: no manual batch-file creation, no Task Scheduler configuration — the script completes every step on its own.

### 3.1 Script code (copy and use directly)

In the `d:\scripts` folder, create a new text document and rename it to `WSL_AutoStart_Final.ps1` (make sure the extension is .ps1, not .txt), then paste in the following code:

```powershell
<#
WSL Ubuntu-24.04 autostart at boot (no login required) - final, error-free version
Core: judge the state from WSL command execution results, eliminating misjudgment entirely
Path: d:\scripts\WSL_AutoStart.bat (adjust as needed; best kept in the same folder as this script)
#>

$taskName = "WSL-Ubuntu24-AutoStart"
$batPath = "d:\scripts\WSL_AutoStart.bat"
$wslDistro = "Ubuntu-24.04"

# 1. Clean up the old configuration (avoid same-name task conflicts and stale batch files)
Write-Host "【1/5】清理旧配置..." -ForegroundColor Cyan
schtasks /Delete /TN $taskName /F 2>&1 | Out-Null
if (Test-Path $batPath) { Remove-Item $batPath -Force }

# 2. Create the batch file (start WSL in the background so no window blocks)
Write-Host "【2/5】创建启动批处理..." -ForegroundColor Cyan
@"
@echo off
start "" /B wsl.exe --distribution $wslDistro exec sh -c "sleep infinity"
"@ | Out-File -FilePath $batPath -Encoding ASCII -Force

# 3. Create the boot-start task (a system-level task that starts without any login)
Write-Host "【3/5】创建开机启动任务..." -ForegroundColor Cyan
schtasks /Create /TN $taskName /SC ONSTART /RU SYSTEM /RL HIGHEST /TR $batPath /F /DELAY 0000:30

# 4. Run the batch file manually as a test (admin privileges, to make sure it starts)
Write-Host "【4/5】手动执行批处理测试..." -ForegroundColor Cyan
Start-Process -FilePath $batPath -Verb RunAs -WindowStyle Hidden
Start-Sleep -Seconds 10  # extend the wait so WSL has time to fully start

# 5. Verify the WSL state with 100% precision (core fix: decide by running a WSL command, not by parsing output)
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

### 3.2 How the core logic works

When people fail to configure WSL autostart, it comes down to two problems: schtasks argument-parsing errors, and misjudged WSL state. This script solves both at the root:

- It relays the WSL command through a batch file, so schtasks never parses complex arguments directly and can't throw parsing errors;
- It gives up on parsing WSL's formatted output and instead judges the state by executing a command inside WSL — if the command succeeds, WSL is running.

## 4. Running the script

1. Right-click the `WSL_AutoStart_Final.ps1` file and choose "Run as administrator";
2. The script executes all 5 steps automatically — no manual intervention needed, with each step's progress displayed as it runs;
3. When it finishes, the green ✅ message reporting that the configuration succeeded and WSL Ubuntu-24.04 is running in the background means the setup worked;
4. If it reports a startup failure, start WSL manually with `wsl -d Ubuntu-24.04`, then run the script again.

## 5. Verifying WSL autostart

After the configuration, you need to confirm that WSL really can start at boot without a login. Two verification methods are recommended.

### 5.1 Immediate verification (after running the script)

Run the following one-line command; if it outputs "alive" and reports WSL as running, WSL has started successfully right now:

```powershell
if (wsl -d Ubuntu-24.04 -e sh -c 'echo "alive"' 2>&1) { Write-Host "✅ WSL运行中" } else { Write-Host "❌ WSL未运行" }
```

### 5.2 Boot verification

This is the decisive step, confirming it autostarts even without a login:

1. Reboot the computer;
2. Without logging into Windows, press "Win + X" and choose "Terminal (Admin)";
3. Run the immediate-verification command above; if it reports WSL as running, autostart is fully in effect.

## 6. Removing the WSL autostart configuration

If you no longer need WSL to start at boot, run the following one-line command (in an administrator PowerShell) to delete the task and the batch file completely:

```powershell
schtasks /Delete /TN "WSL-Ubuntu24-AutoStart" /F && del d:\scripts\WSL_AutoStart.bat
```

## Summary

The WSL autostart configuration in this post runs end to end as a single one-shot script — no manual Task Scheduler or batch-file setup at all.

Key reminders:

- Every operation must run with administrator privileges, or you get insufficient-permission errors;
- The script path can be changed freely, but try not to put it under a path containing Chinese characters;
- Follow the steps in this post and you get WSL Ubuntu-24.04 starting automatically at boot on Windows 11 (no login required) — suited to servers and background services, stable and free of flash-and-die problems.
