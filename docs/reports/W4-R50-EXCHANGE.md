# W4 R50：我的实验文件与独立 WebDAV 服务候选

日期：2026-12-19。源码提交 **`fa16254e`**；起点 `1ff53761`；中央产品基线
`faa96e1d`（只读参考，未改中央、论文、门户、W3、R49 原目录或任何线上对象）。
改动仅新增 `deploy/coder-candidate/r50/cloud/` 与本报告；未推送、未部署。

## 变更范围

新增 30 个文件：

- `cmd/exchange-dav`：静态 Go HTTPS WebDAV 服务，使用已缓存的
  `golang.org/x/net/webdav` v0.60.0。
- `internal/exchange`：严格 JSON 布尔 auth、generation 撤销、精确挂载门、TLS 校验、
  SecureFS 路径/symlink/特殊文件限制、分段上传的隐藏临时文件与原子发布。
- `tools/exchange_ctl.py`：默认关闭的 plan/credential、PVC/PV/Pod 核验、轮换、撤销、
  快照回滚；`tools/nextcloud_external.py`：临时 Nextcloud `files_external`
  apply/verify/refresh/remove。
- `Dockerfile`、`go.mod/go.sum`、`.gitignore`、`README.md`。
- `examples/options.{active,disabled}.json`、`examples/fixture-nc-1/plan.json`、
  `examples/fixture-nc-1/manifests/{deployment,service,networkpolicy-dav,networkpolicy-cloud}.yaml`。
- `tests/fixtures.json`（共享两人夹具原样复制）、`tests/support.py`、
  `tests/test_exchange_ctl.py`、`tests/test_http.py`、`tests/test_nextcloud.py`、
  `test-local.sh`。

未改 JS/论文、门户、应用菜单、W3 工作区模板、W1/R49 目录、Any PVC/PV/Service、
NetworkPolicy 或正式 Nextcloud。保留工作树原有的三份 R16 未跟踪测试。

## 统一接口与安全属性

- 每人一个单副本 Pod/Service/Deployment，名称
  `exchange-dav-<storage_id>`，命名空间 `coder-u-<coder_uuid>`，唯一 PVC
  `exchange-<storage_id>` 挂 `/data`。Pod 标签固定为 `app=lab-exchange-dav` 与
  `lab.example/storage-id=<storage_id>`；`automountServiceAccountToken: false`、
  非 root UID/GID=绑定 `posix_uid`、drop ALL、read-only root、无 hostPath/
  hostNetwork/privileged，资源 50m/64Mi/64Mi requests、250m/256Mi/128Mi limits。
- DAV URL 固定：
  `https://exchange-dav-<storage_id>.<namespace>.svc:8443/<nc_uid>/<storage_id>/`。
  Nextcloud plan host 带 scheme 和 `/<nc_uid>` 前缀，root 固定 `/<storage_id>`；
  plan 同时给出 R49 风格 `backend: webdav` 与实际 Nextcloud
  `nextcloud_backend: dav`。
- `enabled/tls_verify/enable_sharing/readonly` 严格 JSON 布尔；默认 `enabled=false`。
  `tls_verify` 必须 true、`enable_sharing` 必须 false、`readonly` 必须 false 才允许
  active；字符串 `"true"`、整数、未知字段均拒绝。`enabled=false` 只写禁用 plan，不生成
  auth/credential/manifest。
- 每服务独立 Basic 凭据。`auth.json` 只含 generation 的 SHA-256，无明文；Nextcloud
  控制端凭据文件模式 0600。每次请求重读 auth；generation 变化使旧凭据 401，上传读
  块时 generation 变化使 in-flight 上传失败且不发布。`/healthz` 在 auth disabled
  时返回 503。
- `/data` 必须是 `/proc/self/mountinfo` 中精确挂载点且是可写实目录，拒绝 root、
  symlink 和子目录；证书有效且含 SAN；任一启动门失败退出且不监听。manifest 中
  `--expected-uid` 与 Pod 一致；可选 `--expected-fstype`/`--expected-source` 只由
  W1 证据启用。
- 逐级 Lstat 拒绝路径穿越、symlink（含跨根链接）和特殊文件；目录列举过滤隐藏临时
  文件和特殊项。PUT/COPY 写入同目录隐藏 `.w4-exchange-upload-*.part`，只有
  Content-Length/读取无错误、请求未取消、generation 仍当前才 fsync+原子 rename；
  启动清理残留。
- 标准 PUT 对已存在文件是原子替换；同时同名 PUT 由 DAV 临时锁返回一个 201 和一个
  423，MOVE Overwrite:F 返回 412。R49 Python 文件系统的 no-replace 建议不作为真实
  WebDAV 端点的协议语义（否则 Nextcloud 无法编辑已有文件）；无半文件、完整替换和
  冲突状态由测试覆盖，此选择在本报告明确记录。
- DAV NetworkPolicy 只允许 `lab-cloud` 中已核对的 cloud Pod 标签到 8443；DAV 侧
  egress 为空（无出站需要），cloud 侧只增加向该 namespace/DAV 标签/8443 的 egress；
  独立 policy 文件、不改既有 default-deny。cloud Pod 标签样例取中央只读脚本的
  `app=nextcloud`，实际集群 Pod 标签仍需发布前核验。
- 普通工作区不可伪造 DAV 标签/读取 Secret，依赖 W3 的准入；本模块只提供规格、
  选择器和 `verify --cloud-pod-json`，未实现 W3 准入，不冒充“已现场验证”。

## 依赖与兼容

- W2：六字段绑定、`enabled`、单调 generation、撤权信息。W4 不创建/推断身份，不
  接受学生自报；先按共享 `fixtures.json` 的 `ready` 记录生成，未 ready/未 enabled
  不生成 active 服务。
- W1：每人 `exchange-<storage_id>` PVC/PV、Longhorn 两副本、Retain、RWX、10 GiB、
  `lab-exchange-longhorn`、CSI `driver.longhorn.io`、实际 volumeHandle/claimRef UID。
  W4 只做观察核验，不创建卷；本报告中的 PVC/PV/Pod 核验用合成 JSON，真实对象由
  统筹现场提供。
- W3：配额、工作区 `/exchange` 挂载、准入和撤销动作。真实工作区模板、准入和 W3
  控制器未在本次修改。
- R49 Nextcloud plan 的 name/host/root/credential_ref/安全字段保留；实际 apply 把
  `backend` 映射为安装的 `dav`。Nextcloud mount 是 system mount 但
  `applicable_users=[绑定 nc_uid]`、`applicable_groups=[]`，只对该用户显示；删除按
  “挂载名+绑定用户”定位，避免多用户同名互相误删。

## 实测命令与结果

环境：`/home/jay1an/coder/tools/go/bin`、`/home/jay1an/coder/toolchain/bin`，
`GOPROXY=off GOTOOLCHAIN=local`；无下载。中央临时 Nextcloud 使用
`C=/home/jay1an/coder/development`、现有只读 `target/review-r45.Q8MXYK2w` 缓存。

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud
bash test-local.sh
go test ./... -count=1
```

- `bash test-local.sh`：退出 **0**；Python **13 tests OK**（配置/清单 7、loopback
  HTTPS 5、临时 Nextcloud 1），总耗时 **50.634s**；脚本退出时删除生成的二进制。
- `go test ./... -count=1`：退出 **0**；`go test ./internal/exchange -v` 的 **13 个
  Go 测试全部 PASS**；`go vet ./...` 退出 0；`gofmt -l cmd internal` 无输出。
- `git diff --check 1ff53761 fa16254e` 退出 **0**。
- 隔离 Nextcloud 实测：挂载后 `nc-1` 根目录出现“我的实验文件”，`nc-2` 看不到；
  工作区文件直接可见；写入后**不经手工 scan**的第一次 Nextcloud 读取已返回 200，
  随后 refresh 工具 `files:scan` 实测 **0.25 秒**（目标 30 秒）；Nextcloud PUT 写入
  回到工作区；撤销 generation 后旧挂载读取非 200、health 503、删除挂载后入口消失、
  工作区数据保留；rollback 后重新挂载并读回成功。
- 临时 Nextcloud 信任只用于隔离测试：临时 CA 导入其证书存储、设置
  `default_certificates_bundle_path`、给临时 PHP 加 `curl.cainfo` 并重启，同时
  `allow_local_remote_servers=true`；未设置 `verify=false`，也未触碰正式 Nextcloud。

### 覆盖摘要

- HTTPS loopback：OPTIONS、PROPFIND、GET、PUT、MOVE、DELETE；4 MiB 流式读写；
  MOVE Overwrite:F 412 与并发同名 DAV 423/完整文件；目录改名；断线半文件；SIGKILL
  中途关闭后重启无最终文件/无残留；generation 轮换时 in-flight 上传不发布；旧
  Basic 401；FIFO/跨根 symlink 拒绝；两服务和两账号隔离；默认挂载门拒绝非挂载目录。
- Nextcloud：实际 `files_external` 挂载、用户范围、双向读写、自动可见+refresh 工具、
  撤销/旧挂载拒绝/删除、PVC 保留、rollback 重挂。
- 配置：默认关闭、严格布尔、manifest 最小权限/仅本人 PVC、R49 URL/root、PVC/PV/CSI/
  Pod 标签核验、rotation/revocation/rollback 快照、凭据文件模式。

## 接口样例

- `examples/options.active.json`（需替换真实镜像摘要）、
  `examples/options.disabled.json`
- `examples/fixture-nc-1/plan.json`（无凭据，可由受控发布器重新生成）
- `examples/fixture-nc-1/manifests/*.yaml`（Deployment/Service/双向 NetworkPolicy）
- `tests/fixtures.json`（两人合成绑定/ready/revoked 样例）
- `tools/exchange_ctl.py` / `tools/nextcloud_external.py` 的 CLI 参数见 README。

## 已暴露且未实测的边界

- 真实 Kubernetes 双节点 Longhorn RWX/NFS 挂载、`mountinfo` 实际源、跨节点一致性；
  本模块的 loopback 成功路径使用测试专用合成 mountinfo（服务仍执行同一挂载门并有
  默认拒绝测试），不能替代 W1 现场卷验收。
- 真实 Kubernetes Pod 标签、NetworkPolicy 生效、W3 准入、普通工作区伪造/越权负测；
  样例 cloud 标签来自中央只读脚本，需统筹用真实 Pod JSON 核验。
- 真实 Nextcloud CA/数据库/凭据、真实用户/权限、正式 `files_external` 发布；只用
  临时 SQLite、临时证书/CA、合成 `nc-1`/`nc-2` 和 central `Case`。
- 真实镜像构建（Dockerfile 已给，本轮未拉镜像/执行 Docker build）、真实节点调度、
  卷满、备份恢复、凭据轮换、服务重建和跨用户真实流量。`expected_fstype/source`
  也需 W1 给出证据后才可启用。
- 未改 W3 工作区准入、W2 存储持久化、W1 卷/备份或 Nextcloud UI；正式接入顺序仍按
  W2 pending → W3 配额 → W1 卷核验 → W2 ready → W3 工作区 + W4 网盘 → W1 备份 →
  W2 撤权 → W3/W4 拒绝旧授权。

## 回退方案

1. 先停写并删除 Nextcloud external storage（`nextcloud_external.py remove`），执行
   `exchange_ctl.py revoke` 推进 generation、auth disabled；核验旧挂载/旧 Basic 401、
   health 503、Nextcloud 入口消失。`remove` 按绑定用户定位，不误删其他用户同名挂载。
2. 受控删除该用户的 DAV Deployment/Service 与两条 NetworkPolicy；保留
   `exchange-<storage_id>` PVC/PV、数据、W1 备份和 auth/plan 快照，不改 home。
   `rollback` 只恢复显式指定的已保存 generation，不自动恢复权限；重新 apply 仍须
   当前 W2 授权与 W3 准入。
3. 服务退出、凭据禁用、TLS/挂载门失败均 fail closed；默认关闭状态下旧用户完全不
   生成新对象。正式发布与回退不由本 worker 执行。

## 提交

- 源码：`fa16254e`。
- 报告：本文件提交（见最终回复）。
