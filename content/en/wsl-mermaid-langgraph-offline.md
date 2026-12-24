---
slug: wsl-mermaid-langgraph-offline
title: "Generating LangGraph Flow Diagrams Offline with Mermaid in WSL"
date: 2026-01-02
series: Python Programming
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/156518502
  date: 2026-01-02
translated: 2026-12-25
---

Under WSL (Ubuntu/Debian), generating PNGs from Mermaid offline routinely gets stuck on Chrome Headless downloads, missing dependencies, and version compatibility. This post lays out a minimal setup that takes about 10 minutes and supports one-command automated generation.

## 1. Core pain points

- Chrome Headless download fails with ECONNRESET;
- System shared libraries are missing (e.g. `libnspr4.so`);
- mmdc is incompatible with the installed Chrome version;
- During automated generation, paths don't match and results get misjudged.

## 2. Environment preparation (three steps)

- WSL distro: Ubuntu 20.04/22.04;
- Node.js (LTS) + npm, with the Taobao mirror configured:

```bash
npm config set registry https://registry.npmmirror.com/
```

- Python 3.8+, with IPython installed:

```bash
pip install ipython
```

## 3. Core configuration: Chrome Headless (the critical step)

### 1. Configure the network proxy (if the download fails with ECONNRESET)

Start the proxy tool on Windows (e.g. on port 7897), then run in the WSL terminal:

```bash
export HTTP_PROXY=http://127.0.0.1:7897
export HTTPS_PROXY=http://127.0.0.1:7897
```

### 2. Download Chrome Headless in one command

```bash
npx puppeteer browsers install chrome-headless-shell
```

It is cached automatically under `/home/username/.cache/puppeteer/`.

### 3. Fill in the system dependencies

```bash
sudo apt update && sudo apt install -y libnspr4 libnss3 libatk1.0-0 libgtk-3-0
```

### 4. Verify the Chrome binary

```bash
# Locate the Chrome path
# Take the first find result + strip newlines/carriage returns, assign to CHROM_PATH
CHROM_PATH=$(find /home/$USER/.cache/puppeteer/ -name "chrome-headless-shell" -type f | head -n 1 | tr -d '\n\r')
# Print the path found above
echo $CHROM_PATH
# Verify the version (replace with the find result)
$CHROM_PATH --headless=new --version
```

Printing `Chrome xxx.xx.xxxx.xxx` means success.

## 4. Installing and configuring mmdc (two steps)

### 1. Install a recent mmdc (Chrome-compatible)

```bash
npm install -g @mermaid-js/mermaid-cli
```

### 2. Set the environment variable (takes effect permanently)

```bash
# Append the PUPPETEER_EXECUTABLE_PATH setting straight to ~/.bashrc, reusing the $CHROM_PATH variable defined earlier
echo "export PUPPETEER_EXECUTABLE_PATH=$CHROM_PATH" >> ~/.bashrc
# Reload the configuration
source ~/.bashrc
```

### 3. Quick verification

Create a test file `test.md` containing one mermaid flowchart:

```text
flowchart LR
A[开始] --> B[执行] --> C[结束]
```

Then generate the PNG:

```bash
mmdc -i test.md -o test.png -w 2000 -H 1000
```

If `test.png` (or `test-1.png`) appears in the directory, it worked.

## 5. Python automation: one-command LangGraph flow diagram generation

### 1. Prerequisites

```bash
pip install langgraph
```

### 2.1. Method 1: use langgraph's built-in feature

```python
def display_langgraph_flow(agent):
    png_data = agent.get_graph(xray=True).draw_mermaid_png()
    with open("langgraph_flow.png", "wb") as f:
        f.write(png_data)
```

### 2.2. Method 2: call the mmdc command

```python
import os
import re
import subprocess
from IPython.display import Image, display

def display_langgraph_flow(agent):
    """从 LangGraph Agent 提取 Mermaid，离线生成 PNG 并显示"""
    try:
        # 1. Fixed path, extract the Mermaid text
        script_dir = os.path.dirname(os.path.abspath(__file__))
        mermaid_text = agent.get_graph(xray=True).draw_mermaid()
        mermaid_file = os.path.join(script_dir, "langgraph_flow.md")

        # 2. Save Markdown with a code fence (required by mmdc)
        with open(mermaid_file, "w", encoding="utf-8") as f:
            f.write(f"```mermaid\n{mermaid_text}\n```")

        # 3. Call mmdc to generate the PNG
        png_base = os.path.join(script_dir, "langgraph_flow")
        result = subprocess.run(
            f"mmdc -i {mermaid_file} -o {png_base}.png -w 2000 -H 1000",
            shell=True, capture_output=True, text=True
        )

        # 4. Parse the PNG file actually generated (tolerates the -1 suffix)
        actual_png = None
        match = re.search(r'✅\s*(.+?\.png)', result.stdout, re.IGNORECASE)
        if match:
            actual_png = os.path.join(script_dir, match.group(1).strip())
        else:
            for file in os.listdir(script_dir):
                if file.startswith("langgraph_flow") and file.endswith(".png"):
                    actual_png = os.path.join(script_dir, file)
                    break

        # 5. Verify and display
        if not actual_png or not os.path.exists(actual_png):
            raise Exception("未找到生成的PNG文件")
        print(f"✅ 流程图生成：{actual_png}")
        display(Image(actual_png))

    except Exception as e:
        print(f"❌ 错误：{str(e)}")
```

### 3. Usage

```python
# Pass in the LangGraph Agent object to call it
display_langgraph_flow(your_langgraph_agent)
```

## 6. Pitfall quick reference

- **ECONNRESET on download**: check the proxy, or switch to a phone hotspot;
- **Missing libraries**: run `apt install -y libnspr4 libgtk-3-0`;
- **The `-1` suffix problem**: the function handles it automatically, no manual fix needed;
- **mmdc not found**: get the absolute path with `which mmdc` and use it in the command inside the function.

## Summary

The core flow: download Chrome through a proxy → fill in the dependencies → configure mmdc → generate automatically. Once configured, any Mermaid diagram can be rendered offline, and LangGraph flow diagrams need no repeated setup.
