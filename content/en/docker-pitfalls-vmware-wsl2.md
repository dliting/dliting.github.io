---
slug: docker-pitfalls-vmware-wsl2
title: "Avoiding Docker Deployment Pitfalls in VMware and WSL2"
date: 2026-07-27
series: Systems
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/163241945
  date: 2026-07-27
translated: 2026-12-23
---

With its "build once, run anywhere" promise, Docker has become the mainstream approach to packaging and delivering applications. In practice, though, when containers run in nested environments — a VMware virtual machine, or WSL2 with a natively installed Docker Engine — you often hit non-obvious adaptation problems. Their symptoms are highly deceptive, readily steering troubleshooting toward network faults, service failures, or missing dependencies, burning enormous amounts of debugging time.

This post rounds up the common deployment traps in these two typical host environments, analyzing root causes and workable solutions across four dimensions — network addressing, storage compatibility, timezone consistency, and the release process — as a reference for containerized deployment across environments.

## 1. Network addressing gone wrong: host.docker.internal points to the wrong host

**Typical symptom**

Inside a container, requests to services running on the Windows host via `host.docker.internal` keep getting connection refused; yet from the Linux host where Docker runs, accessing the Windows service directly by IP works fine.

**Root cause**

On Linux (including a Linux VM inside VMware, or a Docker Engine installed directly in WSL2), when you start a container with `--add-host=host.docker.internal:host-gateway`, the `host-gateway` keyword resolves only to the docker0 bridge gateway of the host running the Docker daemon (usually 172.17.0.1) — it cannot punch through to the Windows host above it.

The network layering in such nested environments looks like this:

```text
Windows host → virtualization NAT network (VMware NAT / WSL NAT) → Linux host → Docker bridge → container
```

host-gateway can only locate the Linux host that Docker runs on, while what we actually need to reach is the Windows host at the very top; the two live in different network segments and naturally cannot talk.

**Solutions by scenario**

1. **VMware virtual machine scenario**

In the VMware NAT network, the Windows host's gateway address is usually 192.168.x.1 — completely separate from the Docker bridge's 172.17.0.1.

- In the environment configuration file, replace host.docker.internal directly with the Windows host's actual IP on the VMware NAT network;
- No need to change the host-gateway configuration in the startup script — keep it for addressing services on the Linux-host side.

2. **WSL2 native Docker scenario**

In the WSL NAT network, the Windows host's address corresponds to the current WSL default-route gateway (usually 172.x.x.1).

- Add environment-detection logic to the container startup script: check `/proc/version` to determine whether it is a WSL environment;
- If WSL is detected, automatically fetch the default route's gateway IP and substitute it for the host-gateway keyword, so host.docker.internal points at the Windows host correctly.

**A note**: Docker Desktop for Windows/Mac natively supports host-gateway pointing straight at the host machine; this problem arises only when Docker Engine is installed manually inside a Linux VM or WSL2.

## 2. Storage compatibility quirks: database failures across filesystems

**Typical symptom**

The container crashes and exits immediately after starting; the logs show SQLite disk I/O errors complaining that WAL mode cannot be set, and the container enters an infinite restart loop.

**Root cause**

This problem concentrates in WSL2 environments. WSL2 accesses Windows' native NTFS filesystem through the 9p protocol (the `/mnt/c`, `/mnt/d` mount paths), while SQLite's WAL (write-ahead logging) mode depends on mmap memory mapping and shared-memory mechanisms — operations the 9p protocol does not support.

If the container's data directory is bind-mounted to a Windows filesystem path, the database files end up on a 9p mount point, and enabling WAL mode will inevitably trigger I/O errors.

**Solutions**

- **Quick fix**: mount the data directory separately on WSL's native ext4 filesystem (a dedicated data directory under the user's home directory, say). Only the data directory needs the native filesystem; the project code can stay on the Windows partition.
- **Long-term**: migrate the whole project onto the WSL native filesystem, eliminating 9p compatibility issues entirely. The cost: Windows-side IDEs and tools must reach project files through the WSL network path.

## 3. Timezone skew: business-logic failures from an 8-hour gap

**Typical symptom**

The container runs normally, but business data loading keeps failing; calls to the external data service always return empty results, and the service's health endpoint goes unresponsive for long stretches.

**Root cause**

Docker containers default to the UTC timezone. If business code generates query parameters in local time while the external service it depends on stores and processes data in Beijing time (UTC+8), an 8-hour window skew appears — the container's query range completely misses the time interval where valid data lives, so empty results come back naturally.

Problems of this kind are extremely well camouflaged, easily misdiagnosed as "the service has no data", "interface failure", or "permission problems", and carry a very high troubleshooting cost.

**Solution**

Configure the timezone fully at image-build time. Three conditions must all be met — leave out any one and it fails:

1. Install the tzdata package, providing the full timezone data files;
2. Set the timezone environment variable via `ENV TZ=Asia/Shanghai`, for the system libc to read;
3. Create a symlink pointing `/etc/localtime` at the corresponding timezone file, as the fallback for applications that ignore the environment variable.

## 4. Release-process hazards: configuration overrides and missing assets

### Trap 1: environment configuration overwritten by the release package

**Symptom**: after deploying an update, a previously healthy service starts failing to connect; inspection shows the environment configuration was reset to defaults.

**Root cause**: environment-specific configuration files (an env file holding addresses and credentials, say) were added to the version-control ignore list, but the file still exists locally on the dev machine. If the packaging step doesn't exclude it, the local default config gets baked into the release package and overwrites the customized configuration on the target environment at deployment.

**Solutions**:

- When building the release package, explicitly exclude environment-specific content such as per-environment config files and runtime state files;
- Use a standardized build script and add a guard to the deployment logic: configuration files already present on the target environment must not be overwritten by the new package.

### Trap 2: missing static assets disabling feature routes

**Symptom**: the health check passes, but hitting a specific feature path returns 404 — that feature is unavailable.

**Root cause**: some business routes check, at service startup, whether their static-asset directory exists, and register the route only if the assets are complete. If the release package omits that directory, the route never gets loaded, and requests naturally 404.

**Solutions**:

- Make sure the release package contains the complete runtime static assets, and verify the key asset directories after deployment;
- After asset updates, restart the container so the service re-detects and re-registers the corresponding routes.

## 5. Post-deployment verification and operations advice

A container that starts successfully is not the same as a service that works. After deployment, run a standardized verification pass to catch hidden problems early:

- **Network connectivity check**: from inside the container, test access to the external dependency services and confirm HTTP status codes are normal, ruling out addressing and connectivity issues;
- **Core endpoint check**: hit the health-check endpoint and the core business endpoints, confirming responses match expectations;
- **Basic configuration check**: verify in-container basics such as timezone and the data directory's mount type;
- **Log inspection**: after startup, scan the container logs for errors or abnormal loop behavior.

For remote deployments, an automation tool that supports both SSH command execution and file transfer improves deployment efficiency and operational consistency.

## Closing remarks

Docker's containerized packaging masks a great deal of application-level run-time variation, but the underlying host environment's network architecture, filesystems, and system configuration still materially affect how containers run. In nested virtualization scenarios such as VMware VMs and WSL2, stacked network layers, filesystem protocol translation, and differing system defaults all create invisible traps.

Assess the host environment's characteristics thoroughly before deploying, and adapt network, storage, and timezone accordingly; isolate environment configuration and verify asset completeness in the release process; and run the standardized verification steps after deployment. Only then can Docker's delivery advantages truly pay off, with fewer unexpected failures.
