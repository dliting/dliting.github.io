---
slug: incremental-image-build-and-distribution
title: "镜像增量构建与增量分发的两种方法"
date: 2026-12-22
series: 容器技术
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/172886189
  date: 2026-12-22
---
服务通常以容器镜像的形式发布：Dockerfile描述构建步骤，构建器按步骤生成镜像，推送进仓库，各节点再拉取。镜像由若干只读层叠加而成，每条步骤通常产生一层。一次发布要传多少数据，取决于改动落在哪一层。

本文讲两种省掉重复的办法。构建侧用Buildx，它是Docker的命令行插件，调用BuildKit这个构建引擎，上次算过的步骤可以直接复用。分发侧用Registry，也就是镜像仓库服务，Docker Hub、Harbor和各家云厂商的镜像服务都是它的实现；它按内容判断对象是否已经存在，已有的就不再传。两者都依赖同一套东西：层、清单和摘要。

先看问题。一次发版，代码只改了一处版本号：`app.txt`里的`v1`变成`v2`，旁边的资源文件一字未动。构建只用了几秒，日志里好几行`CACHED`，推送却又要传几百兆。原因是这个字符和几百兆资源进了同一层：内容摘要随之一变，整层都要重传。

下面先把这个现象算清楚，再分别看两种方法怎么用、各自省在哪，然后拆开层与摘要的机制，最后用本地仓库验证一遍，并给出一份按现象定位的排查顺序。

## 一、一个字符影响多大范围

设想一个静态资源服务：镜像里放一个几十兆的资源包`assets.bin`，和一个只有一行版本号的文本文件`app.txt`，每次发版只改后者。两个Dockerfile分别是整目录一次复制、以及先复制资源再复制版本号。

```dockerfile
# 写法 A
FROM scratch
COPY data/ /app/

# 写法 B
FROM scratch
COPY data/assets.bin /app/
COPY data/app.txt /app/
```

`scratch`表示从空文件系统开始，这样层里只有这两个文件，便于对照；真实项目会叠在基础镜像之上，机制相同。两种写法最终的`/app/`内容一样，差别要到第二次发布时才显出来。

**镜像层记录的是这一步相对下层文件系统的变化。** 写法A的输入是`data/`下全部文件，`app.txt`一变，这一层的摘要就不同；重建时`/app/`相对下层还是空的，两个文件都要重新写进新层。写法B执行最后一条`COPY`时，资源已经在下层，这一层只记录`app.txt`一个文件。

每一层都有一个根据该层字节算出的标识，称为内容摘要（digest）。下表用字母简写摘要：R是资源层，T是文本层，M是两者合在一起的层，数字对应版本；假设接收方只保留了同一种写法的v1。

| 布局 | v1的层 | v2的层 | 接收方缺少的内容 |
|---|---|---|---|
| 一次复制 | M1 | M2 | M2，包含资源和新版文本 |
| 分开复制 | R、T1 | R、T2 | T2，只包含新版文本 |

后面的实验会实测这两个数：M2约4 MB，T2只有135字节。两版文本本身都只有3字节，多出来的部分是文件名、权限等归档信息和压缩开销；M2比R大几十字节，同样来自两个层的条目差异。**只改一个字符，写法A要重传整个资源包，写法B只传一个文本层。**

这里有两个不同的比较对象。**生成一层时，比较的是当前这一步和它的下层。发布一个版本时，比较的是新版引用的对象和接收方已有的对象。** 理解了这一点，就能解释为什么只改了一个字符，推送量却取决于它和哪些文件放在一起。

## 二、方法一：用Buildx复用构建结果

上例中的资源只需要复制，构建本身没什么可省的。实际项目中，耗时更多在下载依赖、编译和打包，这一步也最容易被整段重跑；Buildx能省下多少，取决于Dockerfile有没有给构建器留出判断依据。以一个Python服务为例：依赖写在`requirements.txt`里，入口是`src/main.py`，`pip install`一次要几十秒。先看一种常见写法。

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install -r requirements.txt
CMD ["python", "src/main.py"]
```

这个写法在本机改代码时，最直接的感受是构建变慢：只改了`src/main.py`，为什么连`pip install`也要重跑？

构建器能看到`RUN`的命令行，却很难事先知道命令会读取哪些文件。安装脚本可能读取本地包，也可能根据目录中的文件生成代码。上面的`COPY . .`已经把新源码放进了安装步骤的输入。即使命令和依赖清单都没变，构建器通常也得重新执行它。

如果安装依赖只需要`requirements.txt`，可以把这项约束直接写进Dockerfile。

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

要验证拆分是否生效，连续构建两次：第一次全量，第二次只改一行源码，看安装步骤是否还有`CACHED`。命令是`docker build --progress=plain .`。假设基础镜像未变、上次的缓存仍在，第二次构建的日志应当出现类似下面的结果，这里省略了步骤编号和耗时。

```text
COPY requirements.txt ./                          CACHED
RUN --mount=type=cache,... pip install ...         CACHED
COPY src/ ./src/                                  DONE
```

没有安装Buildx时，去掉`--progress=plain`，改用`DOCKER_BUILDKIT=0 docker build .`。日志格式不同，命中的步骤显示`Using cache`。

安装步骤的输入不止`requirements.txt`一个文件。清单里如果还有`-r base.txt`、`-c constraints.txt`或本地包路径，就要把这些文件也放在安装步骤之前。可以用`.dockerignore`排除日志、虚拟环境和测试输出，避免无关文件进入构建上下文。

### 两种缓存各省了什么

上面同时用到了BuildKit的构建步骤缓存和pip自己的缓存。改一次代码，再改一次依赖，两次构建就能分清。

| 这次改了什么 | 安装步骤 | 挂载到`/root/.cache/pip`的目录 |
|---|---|---|
| 只改源码 | 命中步骤缓存，跳过安装 | pip没有启动，用不到它 |
| 更新一项依赖 | 安装命令重新执行 | pip可以复用仍适用的下载内容和预编译的wheel包 |
| 换到未导入缓存的新构建机 | 重新执行 | 目录通常为空，需要重新获取依赖 |

`--mount=type=cache`让构建器在多次执行之间保留一个目录。目录里的缓存不会随这条`RUN`写入镜像，安装到Python环境的包则会留下来。构建器可以回收缓存，所以即使挂载目录为空，构建也应能成功。

### 哪些变化会让缓存失效

BuildKit把构建过程表示成依赖图。判断一个步骤能否复用时，可以先看操作本身、它依赖的上游结果和这一步从构建上下文复制的文件。沿着同一条依赖链，上游变化会影响下游。没有依赖关系的阶段可以分别复用缓存。

有两个容易误判的例子。对`COPY`和`ADD`，只改文件的修改时间（mtime）不会使缓存失效，文件权限等元数据则可能影响判断。对普通的`RUN pip install ...`，远端软件源发布了新版也不会主动使缓存失效。需要更新时，应明确更新依赖清单或让相应步骤重跑。检查基础镜像是否更新可以用`--pull`，它和禁用步骤缓存的`--no-cache`解决的是不同问题。

### 临时构建机如何复用结果

步骤缓存默认留在本机，换成新机器就没了。Buildx可以把缓存导出到镜像仓库，下次构建再导入，这是它比`docker build`多出来的能力。下面是给每次分配新机器的持续集成（CI）环境准备的，`repo`换成自己的仓库地址，并先执行`docker login`。

```bash
repo=registry.example.com/team/app
docker buildx build --progress=plain \
  --cache-from "type=registry,ref=$repo:buildcache" \
  --cache-to "type=registry,ref=$repo:buildcache,mode=max" \
  --tag "$repo:v2" --push .
```

`v2`供运行节点拉取，`buildcache`供下次构建导入。`mode=max`还会导出中间阶段的构建缓存，适合编译耗时的多阶段构建。不要指望它顺便把pip的缓存挂载目录也带到新机器上。

如果日志中大部分步骤都已命中，整条流水线依然很慢，可以把导入缓存、执行构建、导出缓存和推送镜像的时间分开看。多导出一份很大的中间结果，有时比下次重新计算还费时。

这些能力legacy构建器都没有：它按顺序逐步执行，缓存只留在本机，不认`# syntax`和`--mount`，也不能导出缓存或构建多平台镜像。Docker 23.0起`docker build`默认走BuildKit，更早的版本或显式设了`DOCKER_BUILDKIT=0`时才会退回legacy。

## 三、方法二：用Registry复用镜像层

回到第一节那个资源服务。即使构建步骤全部命中，把镜像推到一个空的registry（镜像仓库服务），仍要上传它所需的全部对象。Registry这一侧能做的只有一件事：按内容摘要比对，已有的对象不再传。

推送前，客户端先向目标仓库逐个查询对象是否存在。

```http
HEAD /v2/team/app/blobs/sha256:<digest>
```

返回`200`表示已有该对象，直接跳过。返回`404`时，如果同一仓库服务中的另一个仓库有它，客户端可以尝试跨仓库挂载，这需要服务端支持和相应权限；没有可复用的对象，才上传数据。上传按图下半部的顺序进行：`POST`创建会话，`PATCH`追加数据，`PUT`提交并由服务端校验摘要；协议也支持整块上传。配置和各层就绪后，客户端再发布引用它们的清单。

![单平台镜像的对象关系和上传流程](/assets/img/incremental-image-build-and-distribution/193453f3d7f54be3987a3b9f003d1416.png)

*图上半部是清单引用的对象，绿色那层仓库已有、直接跳过，橙色那层才需要上传；下半部是一个缺失对象的上传过程，多个对象可以并行上传。*

镜像进入仓库之后，同样的规则还会继续作用在接收方身上。

### 拉取时为什么新节点更慢

推送结束后，接收方从仓库换成了每一台运行节点。假设一个服务的基础环境和依赖792 MB，应用层8 MB，合计800 MB。新版只替换应用层，大小仍为8 MB。以下按压缩后的十进制MB估算。

| 接收方 | 已有内容 | 缺少的层数据 | 100 Mbit/s下的理想传输时间 |
|---|---|---:|---:|
| 保留旧版的仓库 | 基础环境和依赖 | 8 MB | 0.64秒 |
| 保留旧层的运行节点 | 基础环境和依赖 | 8 MB | 0.64秒 |
| 新节点 | 无 | 800 MB | 64秒 |

100 Mbit/s相当于每秒12.5 MB。只算层数据，旧节点需要`8 ÷ 12.5 = 0.64`秒，新节点需要`800 ÷ 12.5 = 64`秒。十台新节点各自从仓库拉取，仓库出口就要承担约8 GB的流量。

这些数字没有计入请求往返、配置、清单、重试和解压。若下载量很小，拉取仍然很慢，可以接着检查解压时的CPU占用、磁盘吞吐和小文件数量。若镜像已经就绪，再看应用初始化和就绪探针。

在Kubernetes里，这套机制直接体现在发布速度上。`imagePullPolicy: Always`每次都向仓库重新解析清单，本地已有的层仍然可以复用；反过来，用`IfNotPresent`又反复覆盖同一个标签，不同节点可能运行不同版本，部署时记录镜像摘要、在回滚窗口内保留旧清单及其引用的对象，才能准确找回当时的版本。

节点上的缓存也不是永久的。kubelet在镜像占用超过阈值（默认85%）时回收最久未用的镜像，被回收的层下次要重新下载。滚动更新时每台节点各拉一次，节点多、镜像大，仓库出口就会吃紧。需要提前铺开时，可以用DaemonSet在每个节点上预热镜像；要减少拉取量，仍然回到分层和镜像体积。

和构建侧的复用相比，这一层的节省更稳。Buildx的缓存是尽力而为：Dockerfile改动、基础镜像更新、缓存被清理、换到没有导入缓存的机器，都可能让它一次次落空，只能从头再算几分钟。Registry只看内容摘要，构建机缓存丢光、依赖重新装一遍，只要产出的层字节相同，推送仍然跳过它，节点也照样只拉缺的那几兆代码层。代价是它要求层切得够细：代码和依赖挤在同一层里，这一层一变，再怎么复用也省不下来。

### 同一台机器上还需要仓库吗

开发机上常遇到这种情形：`docker build`明明成功，部署之后Pod却报找不到镜像。先看构建结果导出到了哪里，再看运行服务的进程能否访问这份镜像。Docker Engine和Kubernetes即便都使用containerd，也可能连接不同的实例，或使用不同的命名空间。

- 本机开发时，若构建和运行共用镜像存储，可以直接使用本地镜像；需要把单平台构建结果导入Docker时，用`docker buildx build --load`。
- 多台机器频繁更新时，各节点可以按已有内容分别拉取缺失的层，仓库省下的正是重复下载。
- 离线交付时，`docker save`导出镜像归档。即使用管道直接传给接收端，发送前也没有协商对方已有的层：接收端导入时能去重，已经流过管道的字节却省不下来。

## 四、两种方法背后的原理

两种方法能成立，靠的是同一套对象结构：清单引用配置和一组层，每个对象都有一个按内容算出的摘要。谁都不需要知道上一版是什么，只要摘要对得上，对象就能复用。

### 清单、配置和层

以单平台镜像为例。拉取`app:v2`时，客户端先解析标签，取得镜像清单（manifest）。清单引用一份配置（config）和一组按顺序排列的文件系统层（layers）。多平台镜像通常还多一级索引，客户端先选出匹配操作系统和处理器架构的清单。

回到开头分两层的例子。下面节选了v2清单中用于计算传输量的字段，摘要仍用R、T2代替，大小以字节为单位。

```json
{
  "layers": [
    { "digest": "R",  "size": 4195783 },
    { "digest": "T2", "size": 135 }
  ]
}
```

仓库有R和T1。客户端逐个检查v2的引用，跳过R，上传T2。它甚至不需要知道旧标签叫v1。只要目标仓库能提供R，即便R最早来自另一版镜像，结果也一样。

### 两种摘要

排查时要注意，`docker image inspect`显示的`RootFS.Layers`与清单里的摘要针对的字节不同。

| 在哪里看 | 摘要针对的字节 |
|---|---|
| 清单的`layers[i].digest` | 实际分发的层对象（blob），常见形式是gzip压缩的tar归档 |
| 配置的`rootfs.diff_ids[i]`，也就是这里的`RootFS.Layers` | 解压后的tar字节流，摘要称为DiffID |

把两条路径并排画出来，差别就清楚了：一次文件系统变化先归档成tar，再压缩成blob，两个摘要分别算在压缩的前后。

![同一层内容的两条摘要路径](/assets/img/incremental-image-build-and-distribution/0d51a63609404ebf8ee1f48917edc8ed.png)

*图左是生成层时算的摘要，写进配置；图右是分发对象时算的摘要，写进清单。换一种压缩方式只改变右边那个。*

`COPY`的缓存只比对文件内容与权限，所以`touch`通常不会让缓存失效。重新生成层时却可能改变摘要：同一份tar换一种压缩方式，DiffID不变，清单里的摘要却会变；即使每个文件的正文都相同，归档顺序、权限或时间戳不同，也会改变tar字节流。时间戳是否计入、怎样规范化，不同构建器有各自的做法。

### 分块上传为什么不等于增量分发

这里的“分块”很容易让人想起文件同步工具。假设一个500 MB的层只改动了其中一个文件，新层仍有500 MB，仓库里也没有它。把上传拆成十次请求，合计仍要传约500 MB。**分块决定一次请求传多少，镜像的分层方式决定跨版本能跳过哪些完整对象。**

![把请求切碎与把镜像分层是两件事](/assets/img/incremental-image-build-and-distribution/49ed13c8ddda425bb7f38b0455098446.png)

*图左：改动落在一个大层里，上传拆得再细，总量仍是这一层的大小。图右：按变化频率分层，稳定的大层摘要没变，直接跳过。*

## 五、验证：从两份清单算出增量

开头算的账需要验证。两组对照都只读清单，不启动容器：第一组固定资源、只改版本号，看层的粒度如何影响传输量；第二组连版本号也不动，只加一条标签指令，看配置变化会不会带来新的文件层。

### 准备两种布局

这些命令在Linux的Docker Engine上跑，需要Bash、curl和Python 3，请在同一个Bash会话里依次执行。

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

`curl`返回`{}`说明仓库已经就绪。真实资源常有一两百兆，这里缩到4 MiB，才好在本机把两次推送的数据量比出来。资源用随机数据，因为它不可压缩，能模拟真实资源里最难压缩的那种。

下面定义一个函数，构建指定版本、推送到仓库，再把清单保存到本地。装了Buildx时用BuildKit构建，关掉附加的来源证明，便于直接读单平台清单；没有Buildx时退回自带构建器。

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

第二次推送`apart`时，资源层通常会显示`Layer already exists`。要知道它到底省了多少字节，可以直接取出两份清单中的`digest`和`size`。

### 比较层摘要

把旧版的摘要放进集合，再逐个检查新版的层。每遇到一个缺失的摘要，就累加它的大小。下面把这段逻辑保存成`compare.py`，稍后可以原样再用一次。

```bash
cat > compare.py <<'PY'
import json
import sys

def read_manifest(path):
    with open(path, encoding="utf-8") as f:
        manifest = json.load(f)
    if "layers" not in manifest:
        raise ValueError(f"{path} 不是单平台镜像清单，请先选定平台")
    return manifest

old, new = map(read_manifest, sys.argv[1:])
seen = {layer["digest"] for layer in old["layers"]}
total = 0
for layer in new["layers"]:
    digest = layer["digest"]
    if digest not in seen:
        print("新增层", digest, layer["size"], "字节")
        total += layer["size"]
        seen.add(digest)
print("新增层合计", total, "字节")
print("配置是否改变", old["config"]["digest"] != new["config"]["digest"])
PY

python3 compare.py together-v1.json together-v2.json
python3 compare.py apart-v1.json apart-v2.json
```

下表是一次使用Docker Engine 29.1.3、经典镜像存储、传统构建器和`registry:2`的实测记录，也就是上面脚本退回自带构建器的那条路径。换用BuildKit构建，数字会有出入，来源是随机数据、归档元数据和压缩器。对照时重点看资源层的摘要有没有保留。

| 布局 | v2各层的压缩大小（字节） | 相比v1新增的层数据（字节） |
|---|---:|---:|
| 一次复制 | 4,195,825 | 4,195,825 |
| 分开复制 | 4,195,783 + 135 | 135 |

两个v2的全部层加起来有多大？分开复制是4,195,918字节，比一次复制还多93字节。可换成已经有v1的接收方，分开复制却少传了4,195,690字节。**完整镜像略大，更新时反而传得更少。** 新节点首次拉取时没有旧层可用，自然也享受不到这次节省。

脚本计算的是接收方只有对应v1时缺少的层数据。真实仓库可能还保留着其他版本，能复用更多对象。另一方面，配置、清单和HTTP交互也会产生流量。要测量实际传输量，还需查看仓库访问日志或网络指标。

### 只改配置会怎样

保留`data/app.txt`中的`v2`，给分层版本追加一条标签指令，再推送为v3。

```bash
printf 'LABEL demo.revision="3"\n' >> apart
publish apart v3 && python3 compare.py apart-v2.json apart-v3.json
```

若原有文件层得到复用，预期输出如下。

```text
新增层合计 0 字节
配置是否改变 True
```

`LABEL`写入镜像配置，文件系统没有变化。配置的摘要变了，引用它的清单也随之改变。此时即使镜像摘要不同，接收方也不用再下载任何文件系统层。只改最后一条`CMD`通常也能观察到同样的现象。

实验结束后，`docker image rm`掉这几个临时标签、`docker stop "$reg"`停掉仓库即可，清单和脚本留在`$work`里便于复查。

## 六、总结

回到开头那个字符。它改变的是这一层的内容摘要，而这一层恰好装着几百兆资源。把资源单独放在稳定的下层，接收方只需补上新的文本层；构建时资源不动，那一层也不用重建。**Buildx让构建跳过重复的步骤，Registry让传输跳过已有的对象，两者都依赖同一件事：层的边界切在哪里。**

两种方法各有各的代价，选哪个取决于问题出在哪一段。

| 维度 | Buildx（增量构建） | Registry（增量分发） |
|---|---|---|
| 省什么 | 重复执行的构建步骤 | 重复上传、下载的层数据 |
| 生效条件 | Dockerfile按变化频率分层，缓存能被找回 | 层的内容逐字节相同，对端还留着旧对象 |
| 受益范围 | 本机和接入了同一缓存后端的构建机 | 所有推送方和拉取方，客户端不用改 |
| 代价 | 要维护缓存存储，导入导出本身也占时间和流量 | 仓库要留存旧对象，占存储；标签被覆盖后旧版本可能被回收 |
| 帮不上的地方 | 缓存失效、换机器又没导出缓存时，仍要全量构建 | 层本身变了就得整层重传，首次拉取无从复用 |
| 缺省时 | legacy构建器顺序执行，缓存留在本机，不认`--mount`和多平台 | 直接用`docker save`传包，发送前不协商对方已有的层 |
| 相对另一方的优势 | 省的是重复计算，构建多少次就省多少次，与集群规模无关 | 不需要改Dockerfile，也不需要构建机能连上缓存后端；一次上传，所有下游和节点都能复用 |

Registry的优势在覆盖面：它不要求构建侧配合，也不要求客户端做配置，上传一次，所有拉取方都能按摘要跳过已有的层，收益随节点数和镜像副本数放大；不过层切得太粗时，它同样帮不上忙。Buildx的优势在频次：同一条流水线反复构建，省下的是每次都要重跑的安装和编译。两者不冲突，实际项目里通常一起用。

用到自己的项目上，先看发布慢在哪一步。下面四行按流程先后排列，前两行的问题出在构建侧，查Buildx的缓存；后两行出在分发侧，查Registry里的对象。

| 现象 | 先查什么 | 可以尝试的调整 |
|---|---|---|
| 改一行源码，依赖安装又跑了一遍 | 构建日志中第一个意外未命中的步骤 | 将依赖清单和源码分开复制 |
| 本机快，换到CI就慢 | 是否成功导入缓存，导出花了多久 | 复用构建器，按需导出中间结果 |
| 构建很快，推送仍然很慢 | 两版清单中哪些大层换了摘要 | 分离稳定资源，检查归档顺序和压缩设置 |
| 推送很快，只有新节点启动慢 | 首次拉取的数据量、仓库出口和解压时间 | 缩小最终镜像，按需预拉取，控制并发 |

决定是否拆层时，可以翻出最近几次发布的清单，按大小找出反复更换摘要的层，再看里面有没有很少变化的大文件。总是一起更新的文件，拆开往往收益有限。**把更新频率相差很大的内容分开，才有机会让下一次发布跳过最重的那部分。**

## 延伸阅读

- Docker文档：[构建缓存失效规则](https://docs.docker.com/build/cache/invalidation/)、[缓存挂载与优化](https://docs.docker.com/build/cache/optimize/)、[Registry缓存后端](https://docs.docker.com/build/cache/backends/registry/)
- OCI规范：[镜像清单](https://github.com/opencontainers/image-spec/blob/main/manifest.md)、[镜像配置与DiffID](https://github.com/opencontainers/image-spec/blob/main/config.md)、[镜像分发协议](https://github.com/opencontainers/distribution-spec/blob/main/spec.md)
- 运行环境：[Docker的containerd镜像存储](https://docs.docker.com/engine/storage/containerd/)、[Kubernetes镜像拉取策略](https://kubernetes.io/docs/concepts/containers/images/)
