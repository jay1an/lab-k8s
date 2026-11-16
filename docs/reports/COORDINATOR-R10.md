# R10 联合构建完成：四份镜像归档与配额辅助程序

日期：2026-11-16 UTC。**本轮已授权构建范围完成并通过验收**：用户安装工具后，统筹以
普通用户完成静态 helper 编译、四个镜像构建/导出和 OCI 归档独立验证（4 passed / 0 failed）。
没有启动最终服务镜像、导入集群或部署平台。定位 `coordination-round10-build-accepted-v1`。

## 已有授权

用户在离线发布包通过后回复“确认”，授权按
[联合构建计划](../coordination/JOINT-BUILD-R10.md) 安装 Buildah/GCC 及必要依赖、
编译 quota-helper、构建 Policy/Runtime/Resources/Portal 四个本地 OCI 镜像归档。
这些步骤后续无需重复询问授权。此授权不包含集群部署或镜像导入、真实账号/库/Secret、
NFS/硬配额和 DNS/TLS/网关写入。

## 最终交付

目录：`/home/jay1an/coder/target-r10/build-20261116T155227Z`，0700、新目录、不覆盖原包。
**58 个文件**有完整 SHA256SUMS，整包校验 exit 0；四份 OCI 总计 549,686,784 字节。
包含四份归档、完整构建上下文、编译 helper、实际镜像来源、构建命令/日志及验证器。

| 服务 | 实际导出 manifest digest | 镜像配置中的 USER |
| --- | --- | --- |
| lab-policy | `sha256:68be16d93a77581381688fcd3101be1547eb8c4ed18c180c041b13dee42a5822` | `65532:65532` |
| lab-runtime | `sha256:9918f5b03ce935b91f2ab86857a53017b2123860083b6447daa242d9d172f763` | `65532:65532` |
| lab-resources | `sha256:bb1ba2df88ccf390a69ef621fa702a1792ee25f0129fe546ed7135c5b54e0e43` | `65532:65532` |
| lab-portal | `sha256:22d71613f14b9af9080c173bdec9eed8be260432b5eaeb33b33ec4269ef57eb5` | `101:101` |

交付 `manifest.json` SHA256：`cc24b13368c75cc84a6a5311a9574a3f303dc9b915707a7912f6bf5eee6d6cba`。
`SHA256SUMS` 文件 SHA256：`18d9ca8c9be05b628bdd54196af36b98e2e7147b6ae5d6876ec6176634c479da`。
`image-provenance.json` 可作为后续渲染的四服务来源输入，但明确标记尚未导入集群/推送。
其中 `localhost/<服务>@sha256:…` 需要后续导入时设置精确运行时别名，不能仅导入 tag 就
假定 Kubernetes 能解析 digest 引用。

## 实际验证

- 工具已安装：Buildah 1.33.7、GCC 13.3.0、现有 runc 1.5.1。APT 历史确认本次
  **36 个新包、没有 Upgrade/Remove 项**；安装时间 15:46:10–15:46:14 UTC。
- 普通用户 `buildah unshare true` exit 0，因而改用本轮私有 `rootless-store` /
  `rootless-runroot`。没有使用计划中的 `/var/lib` 或 `/run` 管理员构建目录，也没有
  借用 Docker/containerd socket；不再需要交互 sudo。
- 已校验的 PG 缓存加载到本轮独立构建存储，三个 Go context 用 `--pull=never`；
  Portal 从固定 amd64 digest 下载。所有 Dockerfile RUN 使用 `--network none`、
  `--http-proxy=false`。12 个 build/inspect/export 操作均 exit 0。
- `verify_images.py` 直接读取四个真实 OCI 归档，核验 manifest/config/每层压缩内容 SHA、
  每层解压 diff_id、linux/amd64、USER 和 ENTRYPOINT/CMD，逐层处理文件覆盖后核对
  三个 Go 程序、Nginx 配置和全部 HTML 文件的精确 SHA。**4/4 通过**。
- 三个 Go 镜像 CMD 为空，入口为各自实际 binary；Portal 保留 `/docker-entrypoint.sh`，
  CMD 精确指向已审查 Nginx prefix/config。以上是镜像内容验证，不是启动验收。
- quota-helper 由冻结 C 源码原生静态编译，ELF 无 INTERP、无 setuid/setgid；源码 SHA
  `cba2b76d79e140b11b8bbe8087b5955a1473200ba996029665e135241231a637`，binary SHA
  `2650b3ce016e823e5ca8d6b7070db264df3de13e1d84ce5c1a284cff78fcaa37`。
  未运行、安装或执行真实 quota 操作。
- 归档复制到最终交付目录后，逐份 SHA 与已通过验证的文件一致，再生成并实际检查
  全文件 SHA256SUMS。原 R9E 发布包再次校验 exit 0，其 imageDigest:null 保持原样。
- 本轮独立构建存储没有遗留构建容器；Buildah 空列表序列化为 null，已按空集记录。
  仅保留本轮镜像缓存，未对共享镜像做清理。

中央执行证据：`target/joint-build-r10-v1/provenance/` 中的 `archive-review.json`、
`toolchain.json`、`apt-install-history.txt`、`quota-helper.json`、`final-bundle.json`、
`final-container-state.json`，以及 `build-operations-go.json` / `build-operations-portal.json`。
交付包保留封包时的验证证据；最后的无容器状态记录在中央暂存目录。

## 授权后初始预检（历史）

- 当前主机 `lab-control-01`，普通用户 jay1an，Linux amd64。根盘剩余约 672 GiB；
  `/run` 剩余约 1.6 GiB。仅盘点，没有修改挂载。
- R9E 接受包及原 R9 制品的 `sha256sum --check --status SHA256SUMS` 均 exit 0；
  中央 checkout 干净。
- 当时安装模拟为 36 个新包、0 升级、0 删除；随后用户已完成安装，见上方实际记录。
- 新建私有目录 `/home/jay1an/coder/development/target/joint-build-r10-v1`，
  复制四个构建上下文，记录逐文件 SHA、来源 ref 和用户本轮授权。
- 仅暂存 Portal Dockerfile 的 FROM 改为已核验的同版本 amd64 digest；保存原件与 diff。
  原发布包、HTML、Nginx、业务源码均未改。
- 已有缓存 `snapshot-2026-11-13/assets/postgres-linux-amd64.oci.tar` 可复用：
  其 index 正好是冻结 FROM 的 `sha256:e3d24f69…`；linux/amd64 manifest 为
  `sha256:e923a22ac074261dd73970c57edf659475bf0497cb9456f17d98ed7cdd3ca913`。
  所选 index/manifest/config/layers 共 16 个 blob 的大小与 SHA 全部通过，PG_VERSION=18.6；
  当时尚未加载；随后仅加载到本轮独立 Buildah 存储，未导入集群。
- 准备本轮 OCI 归档独立检查器 `target/joint-build-r10-v1/verify_images.py`；
  当时仅做语法检查；随后已对四个实际归档执行并通过。

证据：该暂存目录的 `provenance/inputs.json`、`cached-postgres.json`、Portal Dockerfile
原件与差异、`logs/apt-simulation.txt`。尚未创建 `/var/lib/lab-r10-build-v1` 或
`/run/lab-r10-build-v1`。

## 已解除的终端安装前提

`sudo -n true` 返回 `sudo: a password is required`。这是服务器交互认证要求，
不是用户授权缺失或自动审批拒绝。已请求用户在服务器终端执行：

```sh
sudo apt-get --no-install-recommends --no-upgrade install buildah gcc
```

密码只在终端输入，不通过对话接收，不改 sudoers，不借用高权限 socket 或其它权限绕过。
用户随后回复“已完成安装”；普通用户构建能力实测可用，本轮全部构建完成。

## 剩余真实验收与下一步

W1/W2/W3/W4 继续暂停，无需新开 worker。产品冻结仍为 61ebbe4，未代写产品或修改
权限/准入/存储规则。下一步按 `deploy/coder-candidate/JOINT-OPS-R8.md` 准备候选部署：
镜像导入与 digest 别名、最终镜像非 root/只读根启动、候选持久 PG/IdP、正式 HTTPS、
私有 Secret、两位真实 Coder UUID、Home/硬限额、精确两用户准入，再做 CPU/单 T4 与
中文网页及 PTY/IDE 联合验收。Keycloak 镜像本轮仅有先前元数据核验，layer 尚未下载。

这些剩余事项没有在本轮执行或通过。现有构建授权不扩展到部署/真实数据/网关写入；
下一现场窗口须先准备真实输入、对象白名单与保数据回滚，再由用户确认执行范围。
