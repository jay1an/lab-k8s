# R10 联合构建执行记录

状态：**用户已确认范围；普通用户预检与暂存完成，等待终端安装工具**。
本记录是过程状态，尚无四个镜像构建成功的结论。

## 已有授权

用户在离线发布包通过后回复“确认”，授权按
[联合构建计划](../coordination/JOINT-BUILD-R10.md) 安装 Buildah/GCC 及必要依赖、
编译 quota-helper、构建 Policy/Runtime/Resources/Portal 四个本地 OCI 镜像归档。
这些步骤后续无需重复询问授权。此授权不包含集群部署或镜像导入、真实账号/库/Secret、
NFS/硬配额和 DNS/TLS/网关写入。

## 已完成

- 当前主机 `lab-control-01`，普通用户 jay1an，Linux amd64。根盘剩余约 672 GiB；
  `/run` 剩余约 1.6 GiB。仅盘点，没有修改挂载。
- R9E 接受包及原 R9 制品的 `sha256sum --check --status SHA256SUMS` 均 exit 0；
  中央 checkout 干净。
- 安装模拟仍为 36 个新包、0 升级、0 删除；实际安装尚未发生。
- 新建私有目录 `/home/jay1an/coder/development/target/joint-build-r10-v1`，
  复制四个构建上下文，记录逐文件 SHA、来源 ref 和用户本轮授权。
- 仅暂存 Portal Dockerfile 的 FROM 改为已核验的同版本 amd64 digest；保存原件与 diff。
  原发布包、HTML、Nginx、业务源码均未改。
- 已有缓存 `snapshot-2026-11-13/assets/postgres-linux-amd64.oci.tar` 可复用：
  其 index 正好是冻结 FROM 的 `sha256:e3d24f69…`；linux/amd64 manifest 为
  `sha256:e923a22ac074261dd73970c57edf659475bf0497cb9456f17d98ed7cdd3ca913`。
  所选 index/manifest/config/layers 共 16 个 blob 的大小与 SHA 全部通过，PG_VERSION=18.6；
  尚未导入任何存储。
- 准备本轮 OCI 归档独立检查器 `target/joint-build-r10-v1/verify_images.py`；
  仅做了语法检查，须有实际归档后才能宣称镜像通过。

证据：该暂存目录的 `provenance/inputs.json`、`cached-postgres.json`、Portal Dockerfile
原件与差异、`logs/apt-simulation.txt`。尚未创建 `/var/lib/lab-r10-build-v1` 或
`/run/lab-r10-build-v1`。

## 当前外部前提

`sudo -n true` 返回 `sudo: a password is required`。这是服务器交互认证要求，
不是用户授权缺失或自动审批拒绝。已请求用户在服务器终端执行：

```sh
sudo apt-get --no-install-recommends --no-upgrade install buildah gcc
```

密码只在终端输入，不通过对话接收，不改 sudoers，不借用高权限 socket 或其它权限绕过。
工具就绪后继续已批准构建范围，优先使用可用的普通用户构建能力；若必须在管理员终端
执行构建，则交付本轮限定目录/命令，沿用已有范围授权。

当前没有编译 quota-helper，没有运行镜像构建/导出，没有集群或真实数据写入。
