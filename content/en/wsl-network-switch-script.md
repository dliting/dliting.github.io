---
slug: wsl-network-switch-script
title: "A One-Command WSL Network Environment Switcher"
date: 2026-10-27
series: Systems
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/156518703
  date: 2026-10-27
translated: 2026-12-25
---

When you develop in WSL day to day, you often need to reach the network services running on the Windows host — to download open-source software, fetch developer resources, and so on. Switching the related environment variables by hand every time is a chore and easy to mistype. Here is a WSL network-environment control script that takes command-line arguments: one command to turn it on or off, custom ports, adapted to whatever local service runs on Windows, with the configuration reduced to a single step.

## 1. Core features

- Supports three commands — `start`, `stop`, and `help` — simple to operate
- Default port 7897, with custom ports supported (e.g. 7890) to match different local services
- Colored messages, with success, error, and info output clearly separated for easier troubleshooting
- Applies only to the current terminal session and never touches the global environment, reducing the risk of misconfiguration

## 2. The full script (copy it verbatim)

Name the script `proxyctl.sh` (ctl = control, easy to remember); its content:

```bash
#!/bin/bash
# One-command WSL HTTP/HTTPS network environment control script
# Usage: ./proxyctl.sh [start/stop/help] [optional port]

DEFAULT_PORT="7897"  # Default port; adjust to your own local service

# Enable the network environment (custom port supported)
enable_proxy() {
    local port=$1
    local proxy_addr="http://127.0.0.1:$port"
    export HTTP_PROXY=$proxy_addr
    export HTTPS_PROXY=$proxy_addr
    echo -e "\033[32m✅ 网络环境已开启！\033[0m"
    echo -e "\033[36m🔌 地址：$proxy_addr\033[0m"
}

# Disable the network environment
disable_proxy() {
    unset HTTP_PROXY
    unset HTTPS_PROXY
    echo -e "\033[32m✅ 网络环境已关闭！\033[0m"
}

# Help text
show_help() {
    echo -e "\033[34m===== WSL网络环境控制脚本用法 =====\033[0m"
    echo -e "命令格式：./proxyctl.sh [命令] [可选端口]"
    echo -e "支持命令："
    echo -e "  start    开启（默认端口$DEFAULT_PORT，如：./proxyctl.sh start 7890）"
    echo -e "  stop     关闭（无参数）"
    echo -e "  help     显示帮助信息（无参数）"
}

# Main logic: handle the command-line arguments
case $1 in
    start)
        if [ -n "$2" ]; then
            if [[ "$2" =~ ^[0-9]+$ ]]; then
                enable_proxy "$2"
            else
                echo -e "\033[31m❌ 错误：端口必须为纯数字！\033[0m"
                show_help
                exit 1
            fi
        else
            enable_proxy "$DEFAULT_PORT"
        fi
        ;;
    stop)
        disable_proxy
        ;;
    help)
        show_help
        ;;
    *)
        echo -e "\033[31m❌ 错误：无效命令！\033[0m"
        show_help
        exit 1
        ;;
esac
```

## 3. Usage steps (up and running in 3 steps)

### 1. Create the script file

In the WSL terminal, create an empty script:

```bash
touch proxyctl.sh
```

### 2. Write the script content

Edit the file with `vim`, paste the full script above, then save and quit:

```bash
vim proxyctl.sh  # After pasting, press Esc, then : , then wq to save and quit
```

### 3. Grant execute permission (once only)
```bash
chmod +x proxyctl.sh
```

## 4. Quick usage examples

```bash
# 1. Start with the default port (7897)
./proxyctl.sh start

# 2. Start with a custom port (e.g. 7890)
./proxyctl.sh start 7890

# 3. Stop
./proxyctl.sh stop

# 4. Show the help text
./proxyctl.sh help
```

## 5. Key notes

1. Prerequisite for normal use: the matching local service on the Windows side must already be running, listening on the same port configured in the script (7897 by default);
2. Scope: valid only in the current terminal session; a new terminal needs the script run again to turn it on;
3. Making it permanent (optional): to have new terminals load the configuration automatically, add `export HTTP_PROXY=http://127.0.0.1:7897` and `export HTTPS_PROXY=http://127.0.0.1:7897` to `~/.bashrc`, then run `source ~/.bashrc` to apply it;
4. Changing the port: edit the value of `DEFAULT_PORT` in the script to change the default port to match your own local service configuration.

## Summary

This script spares you the repeated hand-editing of environment variables: a simple argument switches WSL's local network configuration to fit development work that relies on network services on the Windows host. The logic is simple and easy to reuse, the barrier to entry is low, and developers who frequently adjust WSL's network environment will find network configuration during development much quicker.
