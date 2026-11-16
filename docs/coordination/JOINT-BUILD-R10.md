# 首个联合窗口：工具、配额辅助程序与镜像归档

状态：**本窗口已完成，四份归档与 helper 编译通过**，见 [R10 验收](../reports/COORDINATOR-R10.md)。
用户已回复“确认”并完成工具安装；随后全部镜像采用普通用户隔离构建，不再需要 sudo。
最终交付 `/home/jay1an/coder/target-r10/build-20261116T155227Z`。下列步骤保留为复现说明，
已完成的步骤不重做、不覆盖原产物。本轮确认不包含部署。
W1 离线发布包已通过 [独立验收](../reports/COORDINATOR-R9E.md)，四 worker 暂停。

## 本窗口范围

执行主机为当前 `lab-control-01`。只安装 Buildah/GCC 及必需依赖、编译 quota-helper、
在专用存储中构建 Policy/Runtime/Resources/Portal 四个 linux/amd64 镜像并导出本地 OCI
归档与来源证据。编译本身使用普通用户。只读盘点及公开镜像元数据查询可继续进行。

集群部署、containerd 导入、registry 推送、数据库/账号/Secret、Home/NFS/真实硬配额、
DNS/证书/网关变更及删除旧数据均不属于本次确认。构建产物通过后再准备这些阶段。

## 1. 输入与预检（普通用户）

```sh
cd /home/jay1an/coder/target-r9e/release-20261116T141825
sha256sum --check --status SHA256SUMS
cd /home/jay1an/coder/target-r9/release-4bc09d3-20261116T130510
sha256sum --check --status SHA256SUMS
cd /home/jay1an/coder/development
git status --porcelain
apt-get -s --no-install-recommends --no-upgrade install buildah gcc
```

校验必须 exit 0，工作树必须干净。打包器本身不自动验证输入包 SHA；这是调用前硬门槛。
重新确认主机、amd64、可用磁盘、`/usr/bin/runc` 以及安装模拟。2026-11-16 模拟为
36 个新包、0 升级、0 删除；如变化，先审阅实际差异。不因查询代理超时修改全局代理。

输入包保持原样，所有产物放新目录；不得修改原包 manifest 中的 null 来伪装已构建。

## 2. 安装（用户已完成）

```sh
sudo apt-get --no-install-recommends --no-upgrade install buildah gcc
```

记录实际新安装列表与版本。若仓库缓存失效需要更新，先记录原因；不执行全系统升级、
服务重启或自动清理。工具安装失败即停，保留日志，不改成使用 Kubernetes privileged Pod。

## 3. 编译 quota-helper（普通用户）

在中央干净 checkout 使用新输出目录（存在即拒绝）：

```sh
cd /home/jay1an/coder/development
python3 scripts/storage/build-helper.py --output target/storage-build-r10-v1
```

脚本检查 amd64 ELF，记录源码、binary SHA 和编译器。保存 `build.json` 与编译器版本；
这一步只编译，**不运行辅助程序，不设置 setuid，不部署，不对磁盘写 quota**。

## 4. 镜像暂存与构建（实测采用普通用户）

使用新目录，例如 `/home/jay1an/coder/development/target/joint-build-r10-v1`；若存在就选新的
运行编号，不复用旧结果。记录该次绝对目录为 `R10_STAGE`（不改 HOME/CODEX_HOME）。
复制已校验包的四个 `contexts/` 到该目录，保留原包；创建本轮空认证文件，公开拉取不登录
registry、不注入任何平台凭据。安装后 `buildah unshare true` 实测通过，因此实际构建存储
为本次 `R10_STAGE/rootless-store` 与 `R10_STAGE/rootless-runroot`；原计划的管理员目录
`/var/lib/lab-r10-build-v1`、`/run/lab-r10-build-v1` 未创建。只使用本轮存储，不连接
Docker/containerd socket，不执行全局 prune。

Portal 原 FROM 为固定版本 tag `nginx:1.27-alpine`。在暂存副本中将**唯一 FROM**等价固定到
下表 linux/amd64 digest，保存前后 Dockerfile 与该次差异；不改 HTML、Nginx 配置或源码。
三个 Go context 已固定 Postgres base digest，先核对原 FROM 一致。

以下为四个 context 逐个执行的实际命令模板；`SERVICE` 仅取 `lab-policy`、`lab-runtime`、
`lab-resources`、`lab-portal`。执行时填入本轮真实 `R10_STAGE`，归档文件不得覆盖。
先将已校验的 PostgreSQL OCI 缓存加载到该独立构建存储；三个 Go 服务的
`R10_PULL_POLICY=never`，Portal 为 `missing`。完整命令和各步 exit 见交付包 provenance。

```sh
buildah --storage-driver vfs \
  --root "$R10_STAGE/rootless-store" --runroot "$R10_STAGE/rootless-runroot" \
  bud --arch amd64 --isolation oci --runtime /usr/bin/runc --network none \
  --http-proxy=false --pull="$R10_PULL_POLICY" \
  --authfile "$R10_STAGE/auth.json" \
  --iidfile "$R10_STAGE/$SERVICE.iid" \
  -t "localhost/$SERVICE:r10-v1" "$R10_STAGE/contexts/$SERVICE"

buildah --storage-driver vfs \
  --root "$R10_STAGE/rootless-store" --runroot "$R10_STAGE/rootless-runroot" \
  push --authfile "$R10_STAGE/auth.json" \
  --digestfile "$R10_STAGE/$SERVICE.manifest-digest" \
  "localhost/$SERVICE:r10-v1" \
  "oci-archive:$R10_STAGE/archives/$SERVICE.oci.tar:localhost/$SERVICE:r10-v1"
```

`push` 的目标是本地 OCI 文件，不是远程 registry。`--network none` 限制 Dockerfile RUN，
基础镜像下载仍需要主机网络。按固定摘要和架构复用已有归档，只补齐缺项；不读取管理
socket 来获取缓存。若网络、OCI runtime 或构建失败，保留证据并停止，不扩大权限范围。
参数依据 [Buildah 1.33.7 构建文档](https://github.com/containers/buildah/blob/v1.33.7/docs/buildah-build.1.md)、
[独立存储参数](https://github.com/containers/buildah/blob/v1.33.7/docs/buildah.1.md) 和
[本地 OCI 导出文档](https://github.com/containers/buildah/blob/v1.33.7/docs/buildah-push.1.md)。

## 5. 公开基础镜像元数据

2026-11-16 已直接查询官方 registry，响应正文 SHA 与 Docker-Content-Digest 一致。
没有下载 layer 或执行镜像；后续拉取仍要核对实际 manifest/config/layer 内容与架构。

| 镜像 | index digest | linux/amd64 manifest digest |
| --- | --- | --- |
| `quay.io/keycloak/keycloak:26.8.2` | `sha256:c68e286cacd87b942ac1939a0a1481461109d6acd3a57dc496969a319a76bbf0` | `sha256:4da21f9a53bcbac1026a0d654b740a81e98e5de4c45457076acc74b4d94b1551` |
| `docker.io/library/nginx:1.27-alpine` | `sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10` | `sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8` |

官方 registry 原始证据位于中央
`target/review-round9e/registry-448d475c/`。Keycloak 本窗口不部署；其元数据缺项已补齐，
持久库、正式 HTTPS、启动与登录验收仍待部署窗口。

## 6. 本窗口成功判据与结束

- quota-helper 编译通过，源码 SHA 对得上冻结产品；没有对真实存储执行。
- 四个镜像实际构建成功；记录 source/frozen/packaging ref、上下文与 Dockerfile SHA、
  base manifest、构建工具版本、每镜像配置/manifest digest、OCI 归档 SHA。
- 解读实际 OCI index/manifest/config，确认 linux/amd64、USER、ENTRYPOINT/CMD 与发货
  内容；用导出后的 manifest digest 作镜像来源，不把 `.iid`、归档 SHA 或 Go binary SHA
  填入部署镜像摘要。
- 独立校验四份归档与原包 SHA；保存本轮 evidence，原包所有 imageDigest 仍为 null。
- 镜像只读根、非 root 启动和正式网络/登录需在后续隔离运行中验证，不能仅凭构建成功通过。

失败只保留本轮日志和产物，不自动卸载共享依赖、不删共享镜像或原包；清理专用目录前
确认没有本轮存活进程。root 生成文件仅可把本轮明确文件的所有权交回用户，禁止递归改旧数据。

完成后按 `deploy/coder-candidate/JOINT-OPS-R8.md` 准备后续窗口：独立持久 PG/IdP 与
OIDC-only → 两个真实 Coder UUID → 精确两用户准入/初始零额度/Home → CPU → 单 T4。
各阶段先审阅真实输入和保数据回滚；本次构建确认不跨越这些后续权限边界。
