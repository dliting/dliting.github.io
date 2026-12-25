---
slug: nvlink-troubleshooting
title: "NVLink故障排除"
date: 2024-05-20
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/139062954
  date: 2024-05-20
---
8 卡 A100 机器断电重启后，CUDA 无法使用，经过排查，发现 NVLink 故障：

```bash
$ nvidia-smi nvlink --status
GPU 0: NVIDIA A100-SXM4-80GB (UUID: GPU-a8559368-36cb-3d0e-3e1c-c85deb806228)
         Link 0: 25 GB/s
         Link 1: 25 GB/s
         Link 2: 25 GB/s
         Link 3: 25 GB/s
         Link 4: 25 GB/s
         Link 5: 25 GB/s
         Link 6: 25 GB/s
         Link 7: 25 GB/s
         Link 8: 25 GB/s
         Link 9: 25 GB/s
         Link 10: 25 GB/s
         Link 11: 25 GB/s
GPU 1: NVIDIA A100-SXM4-80GB (UUID: GPU-d2d7e6de-90df-3f3f-05ab-98aaad0bde1a)
         Link 0: 25 GB/s
         Link 1: 25 GB/s
         Link 2: 25 GB/s
         Link 3: 25 GB/s
         Link 4: 25 GB/s
         Link 5: 25 GB/s
         Link 6: 25 GB/s
         Link 7: 25 GB/s
         Link 8: 25 GB/s
         Link 9: 25 GB/s
         Link 10: 25 GB/s
         Link 11: 25 GB/s
GPU 2: NVIDIA A100-SXM4-80GB (UUID: GPU-09dfe456-5778-e8d4-f809-660bc7270224)
NVML: Unable to retrieve NVLink information as all links are inActive
GPU 3: NVIDIA A100-SXM4-80GB (UUID: GPU-5aa2faec-694a-f582-fc7a-507d8bc84b9e)
……
```

跳过 NVLink 故障卡（GPU 2），发现 CUDA 可以使用：

```bash
$ export NCCL_P2P_DISABLE=1
$ export CUDA_VISIBLE_DEVICES=0,1,3,4,5,6,7
```

本来打算临时禁用 NVLink 模块，因此在 `/etc/modprobe.d/blacklist.conf` 文件中添加了以下行，以禁用特定模块：

```ini
blacklist nvidia-nvlink
blacklist nvidia-uvm
```

然后运行 `sudo update-initramfs -u` 重新生成初始 RAM 文件系统（initramfs）：

```bash
$ sudo update-initramfs -u
```

重启后发现 NVLink 正常了，并没有被禁用。

综合以上信息，应该是断电导致 RAM 文件损坏，导致部分 NVLink 报错。具体而言，因为 `update-initramfs` 命令会重新生成初始 RAM 文件系统（initramfs），其中包含了系统启动时需要加载的驱动程序和模块。

(https://blog.csdn.net/DLite/article/details/139062954)
