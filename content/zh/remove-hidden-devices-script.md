---
slug: remove-hidden-devices-script
title: "用脚本批量删除设备管理器中的隐藏设备"
date: 2023-08-29
series: 系统与底层
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/132555856
  date: 2023-08-29
---
最近迁移系统，要批量删除 Windows 11 设备管理器中的隐藏设备，但网上没有好用的脚本，便写了一个，亲测可用。需要管理员模式在 PowerShell 中运行。

```powershell
$hiddenDevices = Get-PnpDevice -PresentOnly:$false
foreach ($device in $hiddenDevices) {
    Write-Output "Hidden device: $($device.FriendlyName)"
    & "pnputil" /remove-device $device.InstanceId
}
```

(https://blog.csdn.net/DLite/article/details/132555856)
