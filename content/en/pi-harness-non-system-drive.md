---
slug: pi-harness-non-system-drive
title: "Installing Pi Harness on a Non-System Drive in Windows"
date: 2026-10-24
series: Artificial Intelligence
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/168976659
  date: 2026-10-24
translated: 2026-12-25
---

Pi is an AI coding agent harness from pi.dev that by default puts its CLI, cache, harness packages, and session data all under the user directory on the C: drive. This post moves the entire program and its data to the D: drive (or any other data drive) so the system disk stays free; Node.js + npm is assumed to be preinstalled on the machine.

## 1. How it works

Pi has two separate pieces, each with its own location control:

- **The Pi CLI itself**: an npm global package whose install location is controlled by npm's `prefix` setting (`pi.cmd`, dependency packages).
- **The agent runtime data directory**: holds harness packages, session records, configuration files, API keys, cache, and the auto-downloaded fd/ripgrep; controlled by the environment variable `PI_CODING_AGENT_DIR`. Left unset, it defaults to `C:\Users\<username>\.pi\agent`.

**Key point**: the two directories are independent. Changing only the npm prefix moves the program, while the data cache still writes to C: — you must set `PI_CODING_AGENT_DIR` as well.

## 2. Prerequisites

- Windows 10 / Windows 11
- Node.js + npm installed, verifiable with `npm -v`
- Optional: winget (Windows' built-in package manager, used to install fd and ripgrep automatically and fix the download timeouts at Pi startup)
- Permissions: a standard user account is enough; no administrator rights needed

## 3. The recommended route: a one-shot PowerShell script

Script features:

- Prompts for custom paths interactively, with plain Enter accepting the default
- Sets the npm global prefix automatically
- Persists `PI_CODING_AGENT_DIR` as a user environment variable
- Adds the CLI directory to the user PATH automatically
- Detects winget and, when present, silently installs fd and ripgrep (avoiding startup timeouts)
- Pure-English script, no Chinese mojibake problems

Create a new file in Notepad, paste the code below, and save it as `install-pi.ps1` with UTF-8 encoding:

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

## 4. Running the script (dealing with PowerShell's execution policy)

Windows' default policy forbids running ps1 files directly; choose either approach:

**Approach 1: temporary bypass (one run only, recommended for test machines)**

```powershell
PowerShell -ExecutionPolicy Bypass -File C:\scripts\install-pi.ps1
```

**Approach 2: permanently allow script execution for the current user (the common choice)**

```powershell
Set-ExecutionPolicy RemoteSigned -Scope CurrentUser
```

Type Y to confirm, and afterwards you can run `.\install-pi.ps1` directly.

After the script starts:

- Enter the CLI directory, or press Enter to accept the default `d:\tools\pi`
- Enter the data directory, or press Enter to accept the default `d:\tools\pi\agent`
- Confirm with Y to begin the automatic install

## 5. Verifying the installation (must be a fresh PowerShell window)

Environment variables are not refreshed in existing terminals — close every window and open a new one!

```powershell
# Check that the agent data directory took effect; it should print the path you set
$env:PI_CODING_AGENT_DIR

# Check where the pi command lives; it should point to the D drive
where.exe pi

# Check that fd and ripgrep installed successfully
rg --version
fd --version
```

Once verification passes, run `pi` to start it.

Supplement: `pi install -l` is a project-local install — the harness packages land in the current project's `.pi` directory and are not governed by the global `PI_CODING_AGENT_DIR`.

## 6. Uninstall and cleanup script (uninstall-pi.ps1)

```powershell
Write-Host "Uninstall Pi and clean env" -ForegroundColor Cyan
npm uninstall -g @earendil-works/pi-coding-agent
[Environment]::SetEnvironmentVariable("PI_CODING_AGENT_DIR", $null, "User")
Write-Host "✅ Clean done. Please manually delete your pi folders."
```

After running the uninstall script, just delete the `d:\tools\pi` and `d:\tools\pi\agent` folders by hand.

## 7. Common pitfalls

- **The script fails to parse with mojibake**: the file wasn't saved as UTF-8; pick UTF-8 in Notepad's Save As dialog.
- **fd / ripgrep timeout**: winget isn't present, so the script skips them automatically; the core of Pi works fine, just with slower file searching.
- **`$env:PI_CODING_AGENT_DIR` is empty**: the terminal wasn't restarted, or the variable was written to the system variables instead of the user variables.
- **The pi command can't be found**: the PATH hasn't refreshed; check the script's output hints and open a new terminal.
- **Don't mix them up**: `PI_NPM_INSTALL_PREFIX` is exclusive to the official install.ps1 script and does nothing in manual npm install mode — use `npm config set prefix` instead.

## 8. Manual step-by-step (if you don't want the script)

```powershell
# 1. Set the npm global directory
npm config set prefix "d:\tools\pi"
# 2. Add user variable PI_CODING_AGENT_DIR = d:\tools\pi\agent in the environment settings
# 3. Add d:\tools\pi to the user PATH
# 4. Install
npm install -g --ignore-scripts @earendil-works/pi-coding-agent
```
