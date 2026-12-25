---
slug: incremental-image-build-and-distribution
title: "Two Approaches to Incremental Image Build and Distribution"
date: 2026-12-22
series: Systems
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172886189
  date: 2026-12-22
translated: 2026-12-24
---

Services are usually shipped as container images: a Dockerfile describes the build steps, a builder produces the image step by step, the result is pushed into a registry, and each node pulls it. An image is a stack of read-only layers, and each step usually produces one layer. How much data a release has to transfer depends on which layer the change lands in.

This post covers two ways to cut out the repetition. On the build side there is Buildx, Docker's command-line plugin that drives the BuildKit build engine: steps already computed last time can be reused directly. On the distribution side there is the registry — the image repository service — of which Docker Hub, Harbor, and the image services from the cloud vendors are all implementations; it decides by content whether an object already exists, and stops re-sending what is already there. Both rely on the same thing: layers, manifests, and digests.

First, the problem. One release changes a single version number in the code: `v1` in `app.txt` becomes `v2`, and the asset file next to it is untouched by a single character. The build takes a few seconds, the log shows several `CACHED` lines, yet the push uploads several hundred megabytes again. The reason: that character and the several-hundred-megabyte assets live in the same layer — the content digest changes with it, and the whole layer has to be re-uploaded.

Below we first work that number out, then look at how each method is used and where it saves, take apart the mechanics of layers and digests, verify the whole thing against a local registry, and close with a troubleshooting order keyed to symptoms.

## 1. How big a scope one character affects

Picture a static asset server: the image holds an asset bundle `assets.bin` of a few tens of megabytes and a text file `app.txt` with only one version-number line; each release changes only the latter. The two Dockerfiles are a whole-directory copy versus copying the assets first and the version file second.

```dockerfile
# Variant A
FROM scratch
COPY data/ /app/

# Variant B
FROM scratch
COPY data/assets.bin /app/
COPY data/app.txt /app/
```

`scratch` means starting from an empty filesystem, so the layers contain only these two files and the comparison stays clean; real projects stack on top of a base image, and the mechanics are the same. The final `/app/` contents are identical under both layouts; the difference only shows up on the second release.

**An image layer records what this step changed relative to the filesystem of the layer below it.** Layout A's input is every file under `data/`, so when `app.txt` changes, the digest of that layer changes; when rebuilding, `/app/` is still empty relative to the layer below, and both files get written into the new layer again. When layout B runs the final `COPY`, the asset already lives in the layer below, so this layer records only the single file `app.txt`.

Every layer carries an identifier computed from that layer's bytes, called the content digest. The table below abbreviates digests with letters: R is the asset layer, T the text layer, M the layer holding both together, and the digits mark the version; assume the receiver kept only v1 under the same layout.

| Layout | Layers in v1 | Layers in v2 | Content missing from the receiver |
|---|---|---|---|
| One copy | M1 | M2 | M2, containing the assets and the new text |
| Separate copies | R, T1 | R, T2 | T2, containing only the new text |

The later experiment measures both numbers: M2 is about 4 MB, T2 only 135 bytes. Both versions of the text file are 3 bytes themselves; the extra bytes come from archive information such as file names and permissions, plus compression overhead. M2 being a few tens of bytes larger than R likewise comes from the entry differences between the two layers. **Change a single character, and layout A re-uploads the entire asset bundle, while layout B uploads one text layer.**

There are two different comparisons here. **When producing a layer, the comparison is between the current step and the layer below it. When shipping a version, the comparison is between the objects the new version references and the objects the receiver already has.** Once that is understood, you can explain why a push after a one-character change depends on which files it was grouped with.

## 2. Method one: reusing build results with Buildx

In the example above the asset only needed copying; there is little in the build itself to save. In real projects the time goes into downloading dependencies, compiling, and packaging — and this step is also the easiest to rerun end to end. How much Buildx can save depends on whether the Dockerfile gives the builder something to judge by. Take a Python service: dependencies are listed in `requirements.txt`, the entry point is `src/main.py`, and `pip install` takes tens of seconds. First, a common layout.

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install -r requirements.txt
CMD ["python", "src/main.py"]
```

Working on your own machine with this layout, the most immediate impression is that builds get slow: you only changed `src/main.py`, so why does even `pip install` rerun?

The builder can see the `RUN` command line, but it is hard for it to know in advance which files the command will read. An install script may read local packages, or generate code from the files in a directory. The `COPY . .` above has already put the new source into the install step's inputs. Even when the command and the dependency list are unchanged, the builder usually still has to execute it again.

If installing dependencies only needs `requirements.txt`, that constraint can go straight into the Dockerfile.

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt
COPY src/ ./src/
CMD ["python", "src/main.py"]
```

To verify the split took effect, build twice in a row: a full build first, then change one line of source and see whether the install step still shows `CACHED`. The command is `docker build --progress=plain .`. Assuming the base image is unchanged and the previous cache is still in place, the second build's log should show something like the result below; step numbers and timings are omitted here.

```text
COPY requirements.txt ./                          CACHED
RUN --mount=type=cache,... pip install ...         CACHED
COPY src/ ./src/                                  DONE
```

Without Buildx installed, drop `--progress=plain` and use `DOCKER_BUILDKIT=0 docker build .` instead. The log format differs; the steps that hit show `Using cache`.

The install step's inputs are not just the single file `requirements.txt`. If the list also contains `-r base.txt`, `-c constraints.txt`, or local package paths, those files have to sit before the install step as well. A `.dockerignore` can exclude logs, virtual environments, and test output, keeping irrelevant files out of the build context.

### What each of the two caches saves

The layout above uses both BuildKit's build-step cache and pip's own cache. Change the code once, then change a dependency, and two builds tell them apart.

| What changed this time | Install step | The directory mounted at `/root/.cache/pip` |
|---|---|---|
| Source only | Step cache hits, install skipped | pip never started, so it is not used |
| One dependency updated | Install command reruns | pip can reuse the downloads and prebuilt wheels that still apply |
| A fresh build machine that never imported the cache | Reruns | The directory is usually empty; dependencies have to be fetched again |

`--mount=type=cache` lets the builder keep a directory across runs. The cache in that directory is not written into the image with this `RUN`; the packages installed into the Python environment are. The builder may reclaim caches, so the build must still succeed even when the mounted directory is empty.

### Which changes invalidate the cache

BuildKit represents the build process as a dependency graph. Deciding whether a step can be reused comes down to the operation itself, the upstream results it depends on, and the files the step copies from the build context. Along one dependency chain, an upstream change affects the steps downstream. Stages with no dependency between them can reuse their caches independently.

Two examples are easy to misjudge. For `COPY` and `ADD`, changing only a file's modification time (mtime) does not invalidate the cache, while metadata such as file permissions may affect the decision. For a plain `RUN pip install ...`, the remote package source publishing a newer version also does not proactively invalidate the cache. When an update is needed, the dependency list should be updated explicitly or the step made to rerun. Checking whether the base image has an update is what `--pull` is for; it solves a different problem from `--no-cache`, which disables step caching.

### Reusing results on ephemeral build machines

Step caches stay on the local machine by default, and a new machine starts without them. Buildx can export the cache to an image registry and import it on the next build — a capability `docker build` does not have. The following is prepared for CI environments that allocate a fresh machine every time; replace `repo` with your own registry address and run `docker login` first.

```bash
repo=registry.example.com/team/app
docker buildx build --progress=plain \
  --cache-from "type=registry,ref=$repo:buildcache" \
  --cache-to "type=registry,ref=$repo:buildcache,mode=max" \
  --tag "$repo:v2" --push .
```

`v2` is what the runtime nodes pull; `buildcache` is what the next build imports. `mode=max` also exports the build cache for intermediate stages, which suits multi-stage builds where compilation is expensive. Do not expect it to carry pip's cache-mount directory along to the new machine as well.

If the log shows most steps already hitting yet the whole pipeline is still slow, time the cache import, the build, the cache export, and the image push separately. Exporting one very large intermediate result can sometimes cost more than recomputing it next time would.

The legacy builder has none of these capabilities: it executes steps one by one in order, keeps its cache on the local machine only, ignores `# syntax` and `--mount`, and cannot export caches or build multi-platform images. From Docker 23.0, `docker build` goes through BuildKit by default; you fall back to legacy only on earlier versions or when `DOCKER_BUILDKIT=0` is set explicitly.

## 3. Method two: reusing image layers with the registry

Back to the asset service from section 1. Even with every build step hitting, pushing the image to an empty registry still uploads every object it needs. The registry side can do exactly one thing: compare by content digest, and stop re-sending objects that already exist.

Before pushing, the client queries the target repository for each object one at a time to check whether it exists.

```http
HEAD /v2/team/app/blobs/sha256:<digest>
```

A `200` means the object is there and is skipped directly. On `404`, if another repository on the same registry service has it, the client may try a cross-repository mount, which requires server support and the corresponding permissions; only when there is nothing reusable does it upload the data. The upload follows the order in the lower half of the diagram: `POST` creates a session, `PATCH` appends data, `PUT` completes the upload and the server verifies the digest; the protocol also supports single-shot uploads. Once the config and each layer are ready, the client publishes the manifest that references them.

![Object graph and upload flow for a single-platform image](/assets/img/incremental-image-build-and-distribution/193453f3d7f54be3987a3b9f003d1416.png)

*The upper half shows the objects a manifest references: the green layer is already in the repository and skipped directly, only the orange layer needs uploading; the lower half is the upload of one missing object, and several objects can upload in parallel.*

Once the image lands in the repository, the same rules keep applying downstream to whoever receives it.

### Why new nodes pull more slowly

After the push, the receiver changes from one repository to every runtime node. Suppose a service's base environment and dependencies are 792 MB and the application layer 8 MB, 800 MB in total. The new version replaces only the application layer, still 8 MB. The numbers below are estimates of compressed sizes in decimal MB.

| Receiver | Already has | Missing layer data | Ideal transfer time at 100 Mbit/s |
|---|---|---:|---:|
| The repository still holding the old version | base environment and dependencies | 8 MB | 0.64 s |
| A node still holding the old layers | base environment and dependencies | 8 MB | 0.64 s |
| A new node | nothing | 800 MB | 64 s |

100 Mbit/s works out to 12.5 MB per second. Counting only layer data, an old node needs `8 ÷ 12.5 = 0.64` seconds, a new node `800 ÷ 12.5 = 64` seconds. Ten new nodes each pulling from the repository put about 8 GB of traffic on the registry egress.

These numbers leave out request round trips, the config, the manifest, retries, and decompression. If the download volume is small yet pulls are still slow, keep checking CPU usage during decompression, disk throughput, and small-file counts. If the image is already in place, look at application initialization and readiness probes.

In Kubernetes, this mechanics shows up directly in release speed. `imagePullPolicy: Always` re-resolves the manifest from the registry every time, and layers already present locally are still reused; conversely, using `IfNotPresent` while repeatedly overwriting the same tag can leave different nodes running different versions — only by recording the image digest at deploy time and keeping the old manifest and the objects it references within the rollback window can you get that exact version back.

The cache on nodes is not permanent either. kubelet reclaims the least recently used images when image usage passes the threshold (85% by default), and reclaimed layers have to be downloaded again next time. A rolling update pulls once per node; with many nodes and large images, registry egress gets tight. To spread the load in advance, a DaemonSet can pre-warm the image on every node; to cut pulls for real, go back to layering and image size.

Compared with build-side reuse, the savings at this layer are steadier. Buildx caching is best effort: a Dockerfile change, a base-image update, a cache cleanup, a machine that never imported the cache — any of them can make it miss, and you are computing from scratch again for several minutes. The registry only looks at content digests: even if the build machine loses every cache and reinstalls all dependencies from scratch, as long as the resulting layers are byte-identical, the push still skips them, and nodes still pull only the few megabytes of changed code layer. The price is that it demands layers cut finely enough: when code and dependencies are crammed into one layer, and that layer changes, no amount of reuse can save it.

### Do you still need a registry on one machine

A familiar situation on a development machine: `docker build` clearly succeeded, yet after deployment the Pod reports the image not found. First look at where the build result was exported, then at whether the process running the service can reach that image. Docker Engine and Kubernetes, even when both use containerd, may connect to different instances, or use different namespaces.

- For local development, if build and run share the image store, the local image can be used directly; to bring a single-platform build result into Docker, use `docker buildx build --load`.
- When many machines update frequently, each node pulls only the layers it is missing according to what it already has — the registry cuts exactly the duplicate downloads.
- For offline delivery, `docker save` exports an image archive. Even piped straight to the receiving end, there is no negotiation of already-present layers before sending: the receiver can dedupe on import, but the bytes that already flowed through the pipe cannot be given back.

## 4. The mechanics behind both methods

Both methods work because of the same object structure: a manifest references a config and a set of layers, and every object carries a digest computed from its content. Nobody needs to know what the previous version was; if the digests match, the object can be reused.

### Manifests, config, and layers

Take a single-platform image. Pulling `app:v2`, the client first resolves the tag and obtains the image manifest. The manifest references one config and an ordered set of filesystem layers. A multi-platform image usually adds one more index level above, where the client first selects the manifest matching its operating system and processor architecture.

Back to the two-layer example from the opening. Below is an excerpt of the v2 manifest covering the fields used to compute the transfer; digests are still abbreviated R and T2, and sizes are in bytes.

```json
{
  "layers": [
    { "digest": "R",  "size": 4195783 },
    { "digest": "T2", "size": 135 }
  ]
}
```

The repository has R and T1. The client checks v2's references one by one, skips R, uploads T2. It does not even need to know the old tag was called v1. As long as the target repository can serve R — even if R originally came from a different image — the result is the same.

### Two kinds of digest

When troubleshooting, note that the `RootFS.Layers` shown by `docker image inspect` and the digests in the manifest cover different bytes.

| Where you look | Bytes the digest covers |
|---|---|
| The manifest's `layers[i].digest` | The layer object (blob) actually distributed, usually a gzip-compressed tar archive |
| The config's `rootfs.diff_ids[i]`, i.e. `RootFS.Layers` here | The uncompressed tar byte stream; this digest is called the DiffID |

Draw the two paths side by side and the difference is clear: a filesystem change is first archived into a tar, then compressed into a blob, and the two digests are computed on either side of the compression.

![Two digest paths for the same layer content](/assets/img/incremental-image-build-and-distribution/0d51a63609404ebf8ee1f48917edc8ed.png)

*Left: the digest computed when the layer is produced, written into the config; right: the digest computed when the object is distributed, written into the manifest. Switching compression methods changes only the right one.*

`COPY`'s cache compares only file content and permissions, so `touch` usually does not invalidate it. Regenerating the layer, however, can change the digest: the same tar under a different compression keeps the DiffID unchanged but changes the digest in the manifest; and even with every file body identical, a different archive order, permissions, or timestamps change the tar byte stream. Whether timestamps are included and how things are normalized is up to each builder's own approach.

### Chunked uploads are not incremental distribution

"Chunked" here invites a comparison with file-sync tools. Suppose one 500 MB layer changes a single file inside it; the new layer is still 500 MB and the repository does not have it. Split the upload into ten requests and you still transfer about 500 MB in total. **Chunking decides how much one request carries; the way the image is layered decides which whole objects can be skipped across versions.**

![Cutting requests into pieces and layering the image are two different things](/assets/img/incremental-image-build-and-distribution/49ed13c8ddda425bb7f38b0455098446.png)

*Left: the change lands inside one big layer; however finely the upload is split, the total remains the size of that layer. Right: layers cut by change frequency — the big stable layer's digest is unchanged, so it is skipped directly.*

## 5. Verification: computing the delta from two manifests

The math from the opening needs verifying. Both comparisons read manifests only, with no container started: the first group keeps the asset fixed and changes only the version number, to see how layer granularity affects the transfer volume; the second does not even touch the version number and adds one label instruction, to see whether a config change brings a new file layer.

### Preparing the two layouts

These commands run on Docker Engine for Linux and need Bash, curl, and Python 3; run them in order inside the same Bash session.

```bash
work=$(mktemp -d)
cd "$work" || exit 1
reg=$(docker run -d --rm -p 127.0.0.1::5000 registry:2)
addr=$(docker port "$reg" 5000/tcp)
curl -fsS --retry 5 --retry-connrefused "http://$addr/v2/"
mkdir data
head -c 4194304 /dev/urandom > data/assets.bin
printf 'FROM scratch\nCOPY data/ /app/\n' > together
printf 'FROM scratch\nCOPY data/assets.bin /app/\nCOPY data/app.txt /app/\n' > apart
```

`curl` returning `{}` means the registry is ready. Real assets often run to a hundred or two hundred megabytes; shrinking to 4 MiB here is what makes the two pushes' byte counts comparable on a local machine. The asset is random data because it is incompressible, standing in for the hardest-to-compress kind of real asset.

The next block defines a function that builds a given version, pushes it to the registry, and saves the manifest locally. With Buildx installed it builds with BuildKit, turning off the extra provenance attestations so the single-platform manifest can be read directly; without Buildx it falls back to the built-in builder.

```bash
publish() {
  local layout=$1 version=$2
  local tag="$addr/$layout:$version"
  if docker buildx version >/dev/null 2>&1; then
    docker buildx build --load --provenance=false --progress=plain \
      -f "$layout" -t "$tag" . || return 1
  else
    DOCKER_BUILDKIT=0 docker build -f "$layout" -t "$tag" . || return 1
  fi
  docker push "$tag" || return 1
  curl -fsS -H 'Accept: application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json' \
    "http://$addr/v2/$layout/manifests/$version" -o "$layout-$version.json"
}

for v in v1 v2; do
  printf '%s\n' "$v" > data/app.txt
  publish together "$v" && publish apart "$v" || break
done
```

On the second push of `apart`, the asset layer usually reports `Layer already exists`. To know exactly how many bytes that saved, pull `digest` and `size` straight out of the two manifests.

### Comparing layer digests

Put the old version's digests into a set, then check each layer of the new version one by one. For every digest found missing, add up its size. The block below saves this logic as `compare.py` so it can be reused verbatim later.

```bash
cat > compare.py <<'PY'
import json
import sys

def read_manifest(path):
    with open(path, encoding="utf-8") as f:
        manifest = json.load(f)
    if "layers" not in manifest:
        raise ValueError(f"{path} is not a single-platform manifest; select a platform first")
    return manifest

old, new = map(read_manifest, sys.argv[1:])
seen = {layer["digest"] for layer in old["layers"]}
total = 0
for layer in new["layers"]:
    digest = layer["digest"]
    if digest not in seen:
        print("New layer", digest, layer["size"], "bytes")
        total += layer["size"]
        seen.add(digest)
print("New layer total", total, "bytes")
print("Config changed", old["config"]["digest"] != new["config"]["digest"])
PY

python3 compare.py together-v1.json together-v2.json
python3 compare.py apart-v1.json apart-v2.json
```

The table below is one measured run on Docker Engine 29.1.3 with the classic image store, the legacy builder, and `registry:2` — that is, the fallback path the script above takes when Buildx is absent. Building with BuildKit will shift the numbers, whose sources are random data, archive metadata, and the compressor. When comparing, the thing to watch is whether the asset layer's digest was preserved.

| Layout | v2 layer compressed sizes (bytes) | Layer data new versus v1 (bytes) |
|---|---:|---:|
| One copy | 4,195,825 | 4,195,825 |
| Separate copies | 4,195,783 + 135 | 135 |

How large is the sum of all v2 layers? Separate copies comes to 4,195,918 bytes, 93 bytes more than one copy. But for a receiver that already has v1, separate copies ships 4,195,690 bytes less. **The full image is slightly bigger; the update transfers less.** A brand-new node has no old layers available on first pull and naturally enjoys none of this saving.

What the script computes is the layer data missing when the receiver holds exactly the corresponding v1. A real repository may still keep other versions, allowing more objects to be reused. On the other hand, the config, the manifest, and the HTTP exchanges also produce traffic. Measuring actual transfer volume still requires the registry's access logs or network metrics.

### What if only the config changes

Keep `v2` in `data/app.txt`, append one label instruction to the layered layout, and push it as v3.

```bash
printf 'LABEL demo.revision="3"\n' >> apart
publish apart v3 && python3 compare.py apart-v2.json apart-v3.json
```

If the existing file layers are reused, the expected output is as follows.

```text
New layer total 0 bytes
Config changed True
```

`LABEL` goes into the image config; the filesystem does not change. The config's digest changes, and the manifest referencing it changes with it. At that point, even though the image digest differs, the receiver downloads no filesystem layer at all. Changing only the last `CMD` usually shows the same phenomenon.

When the experiment is done, `docker image rm` the temporary tags and `docker stop "$reg"` to stop the registry; the manifests and scripts stay in `$work` for later review.

## 6. Summary

Back to the opening character. What it changes is the content digest of its layer, and that layer happens to carry several hundred megabytes of assets. Put the assets alone in a stable lower layer and the receiver only needs to fetch the new text layer; at build time the asset does not move, so that layer does not get rebuilt either. **Buildx lets builds skip repeated steps; the registry lets transfers skip objects that already exist. Both depend on the same thing: where the layer boundaries fall.**

Each method has its price, and which to use depends on which leg is slow.

| Dimension | Buildx (incremental build) | Registry (incremental distribution) |
|---|---|---|
| What it saves | build steps rerun repeatedly | duplicate layer uploads and downloads |
| When it works | Dockerfile layered by change frequency, cache recoverable | layer content byte-identical, and the peer still holds the old objects |
| Who benefits | this machine and build machines wired to the same cache backend | every pusher and puller, with no client changes |
| Price | cache storage to maintain; import and export themselves cost time and traffic | the repository must retain old objects, costing storage; after a tag is overwritten, old versions may be reclaimed |
| Where it cannot help | on cache misses, or switching machines without an exported cache, a full build is still required | a changed layer is re-uploaded whole, and first pulls have nothing to reuse |
| Fallback | the legacy builder runs steps in order, keeps its cache local, and ignores `--mount` and multi-platform | `docker save` packages shipped directly, with no negotiation of existing layers before sending |
| Edge over the other | saves repeated computation, once per build no matter how many times the pipeline runs, independent of cluster size | needs no Dockerfile changes and no build-machine access to a cache backend; one upload is reusable by all downstream nodes |

The registry's advantage is coverage: it asks nothing of the build side and no configuration from clients; upload once and every puller skips existing layers by digest, with the payoff scaling with node count and image copy count — though when layers are cut too coarsely it cannot help either. Buildx's advantage is frequency: build the same pipeline over and over, and what you save are the installs and compiles that would otherwise rerun every single time. The two do not conflict, and real projects usually use them together.

Applied to your own project, first look at which step of the release is slow. The four rows below are ordered along the pipeline; the first two have their problem on the build side — check Buildx's caches — and the last two on the distribution side — check the registry's objects.

| Symptom | Check first | Adjustment worth trying |
|---|---|---|
| One source line changed, dependency install ran again | the first unexpectedly missed step in the build log | copy the dependency lists and the source separately |
| Fast locally, slow once on CI | whether the cache import succeeded, and how long the export took | reuse the builder, export intermediate results on demand |
| Build is fast, the push is still slow | which big layers swapped digests between the two manifests | separate stable assets, check archive order and compression settings |
| Push is fast, only new nodes start slowly | first-pull data volume, registry egress, and decompression time | shrink the final image, pre-pull on demand, control concurrency |

When deciding whether to split layers, pull up the manifests of the last few releases, find by size the layers whose digests keep changing, and check whether they contain large files that rarely change. Files that always update together usually pay little for being split. **Only content whose update frequencies differ greatly, kept apart, gives the next release a chance to skip the heaviest part.**

## Further reading

- Docker docs: [Build cache invalidation rules](https://docs.docker.com/build/cache/invalidation/), [Cache mounts and optimization](https://docs.docker.com/build/cache/optimize/), [Registry cache backend](https://docs.docker.com/build/cache/backends/registry/)
- OCI spec: [Image manifest](https://github.com/opencontainers/image-spec/blob/main/manifest.md), [Image configuration and DiffID](https://github.com/opencontainers/image-spec/blob/main/config.md), [Image distribution specification](https://github.com/opencontainers/distribution-spec/blob/main/spec.md)
- Runtime environments: [Docker's containerd image store](https://docs.docker.com/engine/storage/containerd/), [Kubernetes image pull policies](https://kubernetes.io/docs/concepts/containers/images/)
