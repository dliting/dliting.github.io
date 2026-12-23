---
slug: nvlink-troubleshooting
title: "Troubleshooting an NVLink Failure"
date: 2024-05-20
series: Systems
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/139062954
  date: 2024-05-20
translated: 2026-12-23
---

After an 8-GPU A100 machine lost power and rebooted, CUDA stopped working. Investigation traced it to an NVLink failure:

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

Skipping the failed NVLink card (GPU 2) got CUDA working again:

```bash
$ export NCCL_P2P_DISABLE=1
$ export CUDA_VISIBLE_DEVICES=0,1,3,4,5,6,7
```

I had originally meant to disable the NVLink module temporarily, so I added the following lines to `/etc/modprobe.d/blacklist.conf` to blacklist the specific modules:

```ini
blacklist nvidia-nvlink
blacklist nvidia-uvm
```

Then I ran `sudo update-initramfs -u` to regenerate the initial RAM filesystem (initramfs):

```bash
$ sudo update-initramfs -u
```

After the reboot, NVLink was back to normal — it had not been disabled at all.

Putting the evidence together: the power loss had corrupted the RAM filesystem, which made some NVLink links report errors. Specifically, `update-initramfs` regenerates the initial RAM filesystem (initramfs), which contains the drivers and modules loaded at boot.
