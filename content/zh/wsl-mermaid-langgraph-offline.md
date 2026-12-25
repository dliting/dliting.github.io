---
slug: wsl-mermaid-langgraph-offline
title: "WSL中使用Mermaid离线生成LangGraph流程图"
date: 2026-01-02
series: Python编程
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/156518502
  date: 2026-01-02
---
在 WSL（Ubuntu/Debian）环境下，Mermaid 离线生成 PNG 常卡在 Chrome Headless 下载、依赖缺失、版本兼容等问题上。本文提供极简配置流程，10 分钟搞定环境，支持一键自动化生成。

## 一、核心痛点

- Chrome Headless 下载报错 ECONNRESET；
- 系统共享库缺失（如 libnspr4.so）；
- mmdc 与 Chrome 版本不兼容；
- 自动化生成时路径不匹配、误判结果。

## 二、环境准备（3 步搞定）

- WSL 发行版：Ubuntu 20.04/22.04；
- Node.js（LTS 版）+ npm，配置淘宝镜像：

```bash
npm config set registry https://registry.npmmirror.com/
```

- Python 3.8+，安装 IPython：

```bash
pip install ipython
```

## 三、核心配置：Chrome Headless（关键步骤）

### 1、配置网络代理（如果网络不通报 ECONNRESET 错）

Windows 启动代理工具（如端口 7897），WSL 终端执行：

```bash
export HTTP_PROXY=http://127.0.0.1:7897
export HTTPS_PROXY=http://127.0.0.1:7897
```

### 2、一键下载 Chrome Headless

```bash
npx puppeteer browsers install chrome-headless-shell
```

自动缓存到 `/home/用户名/.cache/puppeteer/`。

### 3、补全系统依赖

```bash
sudo apt update && sudo apt install -y libnspr4 libnss3 libatk1.0-0 libgtk-3-0
```

### 4、验证 Chrome 有效性

```bash
# 查找 Chrome 路径
# find 结果取第一个 + 清除换行/回车，赋值给 CHROM_PATH
CHROM_PATH=$(find /home/$USER/.cache/puppeteer/ -name "chrome-headless-shell" -type f | head -n 1 | tr -d '\n\r')
# 查看上述路径
echo $CHROM_PATH
# 验证版本（替换为查找结果）
$CHROM_PATH --headless=new --version
```

输出 `Chrome xxx.xx.xxxx.xxx` 即为成功。

## 四、安装配置 mmdc（2 步）

### 1、安装新版 mmdc（兼容 Chrome）

```bash
npm install -g @mermaid-js/mermaid-cli
```

### 2、配置环境变量（永久生效）

```bash
# 直接追加 PUPPETEER_EXECUTABLE_PATH 配置到 ~/.bashrc，使用前面定义的 $CHROM_PATH 变量
echo "export PUPPETEER_EXECUTABLE_PATH=$CHROM_PATH" >> ~/.bashrc
# 生效配置
source ~/.bashrc
```

### 3、快速验证

新建测试文件 test.md，内容为一段 mermaid 流程图：

```text
flowchart LR
A[开始] --> B[执行] --> C[结束]
```

然后生成 PNG：

```bash
mmdc -i test.md -o test.png -w 2000 -H 1000
```

目录出现 test.png（或 test-1.png）即成功。

## 五、Python 自动化：LangGraph 流程图一键生成

### 1、前置准备

```bash
pip install langgraph
```

### 2.1、方法一：利用 langgraph 自带功能

```python
def display_langgraph_flow(agent):
    png_data = agent.get_graph(xray=True).draw_mermaid_png()
    with open("langgraph_flow.png", "wb") as f:
        f.write(png_data)
```

### 2.2、方法二：利用 mmdc 命令

```python
import os
import re
import subprocess
from IPython.display import Image, display

def display_langgraph_flow(agent):
    """从 LangGraph Agent 提取 Mermaid，离线生成 PNG 并显示"""
    try:
        # 1. 固定路径，提取 Mermaid 文本
        script_dir = os.path.dirname(os.path.abspath(__file__))
        mermaid_text = agent.get_graph(xray=True).draw_mermaid()
        mermaid_file = os.path.join(script_dir, "langgraph_flow.md")

        # 2. 保存带代码块的 Markdown（mmdc 必需）
        with open(mermaid_file, "w", encoding="utf-8") as f:
            f.write(f"```mermaid\n{mermaid_text}\n```")

        # 3. 调用 mmdc 生成 PNG
        png_base = os.path.join(script_dir, "langgraph_flow")
        result = subprocess.run(
            f"mmdc -i {mermaid_file} -o {png_base}.png -w 2000 -H 1000",
            shell=True, capture_output=True, text=True
        )

        # 4. 解析实际生成的 PNG 文件（兼容 -1 后缀）
        actual_png = None
        match = re.search(r'✅\s*(.+?\.png)', result.stdout, re.IGNORECASE)
        if match:
            actual_png = os.path.join(script_dir, match.group(1).strip())
        else:
            for file in os.listdir(script_dir):
                if file.startswith("langgraph_flow") and file.endswith(".png"):
                    actual_png = os.path.join(script_dir, file)
                    break

        # 5. 验证并显示
        if not actual_png or not os.path.exists(actual_png):
            raise Exception("未找到生成的PNG文件")
        print(f"✅ 流程图生成：{actual_png}")
        display(Image(actual_png))

    except Exception as e:
        print(f"❌ 错误：{str(e)}")
```

### 3、使用方法

```python
# 传入 LangGraph Agent 对象调用
display_langgraph_flow(your_langgraph_agent)
```

## 六、避坑速查

- **下载报错 ECONNRESET**：检查代理或切换手机热点；
- **库缺失**：执行 `apt install -y libnspr4 libgtk-3-0`；
- **后缀 -1 问题**：函数自动兼容，无需手动处理；
- **找不到 mmdc**：用 `which mmdc` 获取绝对路径，替换函数中命令。

## 总结

核心流程：代理下载 Chrome → 补依赖 → 配置 mmdc → 自动化生成。配置完成后，可离线生成任意 Mermaid 图表，LangGraph 流程图无需重复配置。

(https://blog.csdn.net/DLite/article/details/156518502)
