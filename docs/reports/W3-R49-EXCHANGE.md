# W3 R49 · 网盘入口与工作区接入验证

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `977de1d5` |
| 源码提交 | `4252daf8` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R49-EXCHANGE.md` |

只新增 `deploy/coder-candidate/r49/access/`：离线默认关闭原型、合成契约、测试和说明。
没有修改正式工作区模板、Nextcloud 正式配置、现有工作区、NAS、集群、RBAC、数据库或凭据。

## 设计与实现

### 合成契约

`access/contract.py` 的 `Binding` 严格包含：

```json
{"storage_id":"<32 lowercase hex>","coder_uuid":"<UUID>","nc_uid":"<synthetic>","posix_uid":31011,"enabled":true,"generation":1}
```

`storage_id` 为随机 32 位小写十六进制。注册表拒绝重复的 storage/coder/nc/posix 身份、拒绝根/服务 UID（包括当前 NAS 的 99）、禁止改变身份字段；停用或替换必须提升 generation。会话保存创建时的 generation，每次操作重新核对当前绑定，因此停用/撤销后旧工作区与旧 Nextcloud 会话立即拒绝。其他用户的独立绑定不受影响。

### 同一交换目录

- `access/store.py`：按 `storage_id` 建立私有临时根；相对路径校验拒绝绝对路径、空段、点段、反斜杠、隐藏上传临时名、符号链接和特殊文件。
- 上传先写同目录隐藏 `.upload-*.part`，完成后再原子发布；断线/异常不产生可见半文件，已有目标不被覆盖。
- 相同内容的同 ID 重试幂等；同名不同内容返回 `ConflictError` 并保留原文件。支持改名（目标存在则冲突）、删除、列表刷新和 SHA-256 文件信息。
- 一个用户的工作区和 Nextcloud 适配器共用同一 storage 根，Coder/Nextcloud 两侧都能看到另一端的写入、改名和删除。

### 工作区与 Nextcloud

- `access/workspace.py`：默认关闭（`DEFAULT_EXCHANGE_ENABLED=False`）；显式 `enabled=True` 后为当前 owner 返回 `/exchange` 的 `persistentVolumeClaim` 挂载计划。claim 只能是由绑定派生的 `exchange-<storage_id>`，路径只能 `/exchange`；没有 `emptyDir`、任意本地目录或空目录回落。
- 绑定停用/claim 不是预绑定/owner 不匹配一律拒绝。`isolated_available=False` 返回显式 `import_export` 模式、无挂载；`ExplicitTransfer` 只复制明确选择的普通文件，拒绝符号链接、未完成隐藏文件和路径穿越。
- `access/nextcloud.py`：生成“我的实验文件”的 `webdav` 外部存储计划；每用户 root 固定为 `/<storage_id>`，`credential_ref` 由服务端保存，计划中无密码，禁止客户端凭据，`enable_sharing=false`。`NextcloudAdapter.share()` 直接拒绝。适配器每次通过服务重新核对绑定，停用后旧 Nextcloud 会话同样失效。
- 该原型只模拟服务端授权和文件行为；没有实际 HTTP/WebDAV 或 Nextcloud OCC 操作。

## 执行结果

在候选目录执行：

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint/deploy/coder-candidate/r49/access
python3 -IB -m unittest discover -s tests -v
```

结果：

```text
Ran 11 tests in 0.017s
OK
```

覆盖：两人各自双向工作区/Nextcloud 读写与刷新、改名删除、跨用户目录拒绝、同名冲突保留原件、断线隐藏半文件、符号链接和路径穿越拒绝、工作区 owner/预绑定 claim/`/exchange`/无空目录回落、显式导入导出、默认关闭计划、服务端凭据与关闭分享、99/service UID 和重复绑定拒绝、停用后旧工作区和旧 Nextcloud 会话拒绝。

`git diff --check` 通过，提交后工作树 clean。只使用随机合成 ID、临时目录和本机 Python。

## 模拟与未验证边界

- 真实：临时目录中的文件操作、Python 异常/原子 rename、绑定 generation/授权逻辑。
- 模拟：两名用户、工作区和 Nextcloud 端点，全部通过进程内适配器/临时目录；没有 NFS、Kubernetes Pod、真实 POSIX UID 执行、root squash、NAS 导出、网络隔离、真实 Nextcloud WebDAV、OIDC 账号或服务凭据。
- 当前 NAS 两个 UID 都映射 99 的现象未被本原型修复或验证。原型仅在合成契约中拒绝 99，并要求独立普通 UID；真实隔离仍需 W1 的独立 NAS 导出和 UID/root/path 证据。若无法保证按 UID/路径隔离，只能使用 `ExplicitTransfer` 的显式导入导出，不能启用 `/exchange` 或可写 WebDAV。
- Nextcloud 的 `webdav` backend、`enable_sharing=false`、root 映射和 token/会话撤销尚未在真实 Nextcloud 中执行；等待 W2 的外部存储契约和隔离实例。
- 尚未把该原型接入正式 `workspace/main.tf`、Nextcloud `files_external`、Policy/管理面或任何生产配置；默认关闭，未申请/启用真实挂载。

## 合流依赖与回退

依赖 W1 提供：独立 NAS 导出保留普通 UID、root squash、仅单用户子目录、禁止工作区到 NAS 存储端口、配额/备份/按用户恢复证据。依赖 W2 提供：本人绑定与 WebDAV/Nextcloud 外部存储生命周期、服务端凭据、撤权/刷新契约。两者固定版本并完成两人隔离联调前不启用到现场。

回退只需撤销 `4252daf8` 及本报告提交；没有修改现有模板或生产数据，临时测试目录由 unittest 清理。若原型以后产生私有测试状态，删除本候选自己的临时目录即可，不删除真实 NAS/工作区/Nextcloud 文件。
