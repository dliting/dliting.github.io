---
slug: downloading-huggingface-models-in-china
title: "Several Ways to Download Hugging Face Models in Mainland China"
date: 2024-05-28
series: Artificial Intelligence
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/139253969
  date: 2024-05-28
translated: 2026-12-23
---

To map (redirect) the huggingface.co domain to hf-mirror.com automatically, you can use any of the following methods (Ubuntu examples).

## Method 1: set an environment variable

Point downloads at the mirror by setting the `HF_ENDPOINT` environment variable. This doesn't touch system DNS settings; just add the following line to `.bashrc` or `.profile` in your home directory:

```bash
export HF_ENDPOINT=https://hf-mirror.com
```

From then on, every new terminal will have the variable set automatically. If you use a different shell (zsh, say), you may need to edit `.zshrc` instead.

## Method 2: edit the /etc/hosts file

Map huggingface.co to hf-mirror.com via `/etc/hosts`. This needs administrator privileges. Open the file with a text editor (nano or vim):

```bash
sudo nano /etc/hosts
```

then add the following line:

```text
9.9.9.9 huggingface.co
```

Here 9.9.9.9 is a sample IP; replace it with the actual IP address of the hf-mirror.com mirror. Note that this is arguably not the best approach: it redirects every request to huggingface.co to hf-mirror.com, which can also affect other services that use the huggingface.co domain.

## Method 3: use the huggingface-cli tool

If you download models with `huggingface-cli`, you can pass `--local-dir` to choose the download directory and set the `HF_ENDPOINT` environment variable to select the mirror:

```bash
export HF_ENDPOINT=https://hf-mirror.com
huggingface-cli download --resume-download --local-dir-use-symlinks False model_name --local-dir local_dir
```

Here `model_name` is the model to download and `local_dir` is the local directory to store it in.

## Method 4: use the hfd tool

hfd is a dedicated download tool developed by hf-mirror.com, built on git + aria2 for stable downloads that don't drop. Fetch the hfd script and use it to download models:

```bash
wget https://hf-mirror.com/hfd/hfd.sh
chmod a+x hfd.sh
export HF_ENDPOINT=https://hf-mirror.com
./hfd.sh model_name --tool aria2c -x 4
```

where `model_name` is the model to download.

Of the methods above, setting the environment variable is usually the simplest and most effective: it requires no system-level configuration changes, and it can be scoped to a particular command or script.
