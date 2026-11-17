# 交给原 W2：只修生产身份镜像的只读启动

沿用你现有工作树 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 和分支
`worker/w2-round6-auth-evidence`，不新开 worker/分支。当前该分支 tip 为 `1aeb605`，
中央为 `coordination-round10-build-accepted-v1` / `dee8ff2`。本任务涉及的 W2 身份目录与
中央一致，无需为了取文档整体合并中央或修改其他人的文件。

你是实现 worker，统筹负责后续独立验收。允许普通用户本机测试、rootless Buildah 和
独立合成 PostgreSQL；不要执行 sudo、管理 socket、集群写（含 server dry-run）、真实
账号/库/Secret、NFS/配额、DNS/TLS/网关写。不要读统筹候选证书私钥或既有平台凭据。

## 背景与已经通过的内容

平台采用官方 Coder v2.38.7 + 独立 Keycloak，普通用户只走 OIDC，五位密码、中文、
精确 callback/logout、Lab 管理员与 Coder owner 分离。之前的 R6/R7/R8 业务/身份实验
和完整退出验收已经关闭，不重做。四个 Go/Portal 镜像 R10 已构建并通过实际 OCI 内容
4/4 校验；Portal 最新还在 UID101 + 只读根下真正启动，health 与中文首页都 200。
这四个镜像不返工。本任务只补生产 Keycloak 镜像/启动配置，是额外的第五个镜像。

## 已复现的阻塞，不要仅做静态检查

源码 `deploy/candidate-config/identity/keycloak.yaml` 当前用官方原始镜像，参数是
`start` + `--db=postgres` + `--health-enabled=true` + `--metrics-enabled=false`，同时
`readOnlyRootFilesystem: true`，只给 data 与 tmp 可写挂载。

统筹下载并运行的官方版本固定为 **26.8.2 linux/amd64**：

```text
quay.io/keycloak/keycloak@sha256:4da21f9a53bcbac1026a0d654b740a81e98e5de4c45457076acc74b4d94b1551
```

在私人 user/network namespace、UID1000/GID0、root readonly、data/tmp 可写条件下，
按现有生产参数启动，exit 1，准确错误为：

```text
Changes detected in configuration. Updating the server image.
java.nio.file.FileSystemException:
/opt/keycloak/lib/quarkus/transformed-bytecode.jar: Read-only file system
```

相同镜像与参数的**可写根对照**先完成 `Server configuration updated and persisted`，
然后才因刻意指向 `127.0.0.1:1` 的合成 DB 而 connection refused。该对照只证明自动构建
写入的原因，不是生产健康正例。你必须用真实合成 PG 提交健康正例。

只读证据可直接阅读，勿修改统筹目录：

- `/home/jay1an/coder/development/target/review-round11-7f967bb8/smoke/keycloak.spec.json`
- 同目录 `r11-keycloak-readonly.log`、`r11-keycloak-readonly.result.json`
- 同目录 `r11-keycloak-writable-control.log`、对应 result.json
- 同目录 `run_image.py` 是统筹 QA harness，可复制到自己新 target 目录使用；它检查实际
  UID 映射及网络 namespace，使用 runc readonly root。不要把复制后只过语法当实际启动通过。

## 实现范围

只改 `deploy/candidate-config/identity/` 内镜像构建上下文、生产 Keycloak YAML 和必要的
身份镜像验证/交接脚本；报告 `docs/reports/W2-R11.md`。不改 Policy Go/权限/账本、
Coder 上游、Portal、W1/W3 源码或共享冻结契约。其它目录确实需要改时先在报告提具体建议。

按[官方容器说明](https://www.keycloak.org/server/containers)把 PostgreSQL vendor、health
及 metrics 等构建期选项提前放到镜像 build 阶段，最终使用 `start --optimized`，保持构建
期选项与最终运行一致。配置阶段划分见[官方配置说明](https://www.keycloak.org/server/configuration)。
**不要照抄文档中的 latest 或示范证书**，始终使用上面的 26.8.2 固定摘要。

保留非 root、只读根、drop ALL、no privilege escalation；可写路径只限声明的 data/tmp。
不要把 `/opt/keycloak/lib`、整个程序目录或根目录挂成可写卷，不用 start-dev/H2，不在镜像
里写数据库密码、bootstrap admin 密码、用户密码或私钥，不关闭 TLS/issuer/state 等校验。
IdP 内部 HTTP + host Caddy 终止公开 HTTPS 的方案、端口 8080/9000 和 hostname 不变。
五位密码/中文/回调/退出是后续 realm 配置，不在本轮改成其它规则。

## 实际验证要求

1. 使用已安装 Buildah 1.33.7 的普通用户模式和自己的独立 storage/runroot，构建并导出
   真正 linux/amd64 OCI，保存实际 manifest/config/archive 摘要与源 ref。可复用已校验的
   PG 缓存 `/home/jay1an/coder/snapshot-2026-11-13/assets/postgres-linux-amd64.oci.tar`；
   index `e3d24f69…`，amd64 manifest `e923a22a…`，不连接真实 PG55432 或集群 PG。
2. 原始官方镜像 + 当前 start 参数 + readonly root 作为失败对照；修订镜像 +
   `start --optimized` + readonly root + UID1000/GID0 + 空的可写 data/tmp，连接独立
   **真实合成 PostgreSQL**，实际 `/health/ready` 返回 200。不要只用 `--help/--version`。
3. 丢弃 Keycloak 容器 data/tmp 后重启同一新镜像，仍对同一合成 PG 健康；日志不再自动
   执行 build/augmentation，不出现只读错误。可创建一个合成 realm 标记并重启后读回，
   证明数据在 PG，不能把 H2/本地缓存当持久化。
4. 分别记录 health enabled、metrics disabled 的实际表现；管理 9000 不发布到宿主网络。
   全部测试只在私有网络空间或已登记回环端口，不能绑定 0.0.0.0 的宿主端口。
5. 真实停止后无本次存活进程/容器，退出路径 wait 回收；不要扫前缀删库或清理共享镜像。

源码模板可保留清楚的镜像占位项，但最终交接 YAML/overlay 必须固定本轮实际镜像摘要、
使用优化启动参数，并与实际测试所用配置一致。base/source/config/archive SHA 分别记录，
不能把 image ID 或 tar SHA 当 manifest digest。实际 OCI 不进 Git，输出新私有 target。

## 报告与验收口径

交付代码提交、镜像上下文、实际 OCI 绝对路径、source/base/manifest/config/archive 摘要、
最终 Deployment YAML/overlay 与逐项测试证据，写 `docs/reports/W2-R11.md`。
说明这是合成生产镜像启动/PG 持久化证明，不是集群、正式 TLS、真实账号或 NAS 已通过。
不因本轮成功而重建已通过四镜像、不重新派其它 worker，也不执行现场部署。
