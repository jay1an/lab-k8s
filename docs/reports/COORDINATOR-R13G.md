# R13G：W1 安装包通过，仅 W3 收尾权限发布

2026-11-17，新加坡时间。W1 b3d8100→464e335，W3 a864fbf/e3fd150→86a233c/0529eff；W3 的 144c8a2 补丁在中央已等价存在，跳过空 cherry-pick。没有新增 worker。本轮无 root、集群写、模板上传或工作区创建，线上门户继续 R13F。

## W1 通过，安装阶段待联合执行

中央使用 **实际 install.sh** 在私有临时目录运行 `--dest … --execute --no-units`，不是手工拼安装树；使用已有 quota-helper，没有重编译/重打全包。随后从 `/tmp` 清除继承 LAB_STORAGE_REPO/PYTHONPATH 运行包内 `--help`，成功。

5 项通过：真实安装器产物生成、包外入口可用、executor 和 runner 的启动路径均能解析、安装包可加载本候选配置。`releases/current`、wrapper、`scripts/storage` 已统一。模块本体没变，不重复上轮 40 项矩阵。W1 本轮关闭，**尚未 root 安装或验证实际硬配额/NFS/Home READY**。

## W3 已通过部分

- 真实 version 请求已经带上 CPU profile 的固定缓存镜像、节点、2CPU/4GiB/0GPU、公共卷关闭，以及可信 Home/CA ConfigMap 输入。
- 新建模板请求显式关闭 everyone 默认使用权。
- 实际 CPU profile 的 Terraform validate/console 成功且 stderr 空，不再存在 gpu_pool validation 错误。
- 工作区不再创建固定的共享 CA ConfigMap，启动脚本允许系统 CA fallback；没有扩大 provisioner RBAC。
- 中央启动真实临时 HTTPS 服务，显式私有 CA 可连通、未信任的同一证书被拒。不是只测 SSL context 构造。

## W3 仍未通过的确定问题

1. 官方 SDK `codersdk/templates.go` 的 UpdateTemplateACL 使用 **PATCH**，请求字段是 **user_perms/group_perms**。当前代码使用 PUT + user_acl/group_acl。严格回环服务拒绝 PUT 501，发布入口 exit 1；就算改方法，字段也必须修。
2. 权限写入后没有 GET ACL 读回，也没有第三用户负例。故障注入对 ACL 写入统一应答成功、提供不一致的读回状态，当前代码不发读回请求而直接接受。成员 PATCH 任意 500 也被当拒绝成功，删除了旧有精确错误分类与修改前后不变检查；注入 `detail=database connection unavailable`，publisher 仍 exit 0。
3. **现网真实只读验证**：Coder `v2.38.7+2a7bf82`，`/entitlements` 200，`template_rbac.enabled=false`、`entitlement=not_entitled`、`has_license=false`。官方该 ACL 路由受 templateRBACEnabledMW 保护，修正请求也不代表当前许可可用。不能继续用合成服务 200 冒充免费版支持。

原 W3 需保留明确失败的精细 ACL 模式，同时准备显式、可审查的免费版 Policy gate 方案：模板可见性与实际 Pod 资源创建权限分开说明，不静默回退、不绕许可、不把两成员 ACL 写成已生效。实际执行仍需后续联合验收；没有在现网放开模板。

联合说明仍把 quota 投影写在第7条、保留旧 coder_ca_pem/缓存待导入口径，与本轮报告不一致，一起更新即可，不重做已过功能。

## 证据与分工

- `python3 scripts/review/r13f-entry-probes.py --out target/review-r13g`：8 通过 / 2 失败。W1 5 项均过，W3 参数/输入/私有创建过，发布完成和官方 PATCH 失败。
- `python3 scripts/review/r13g-publisher-errors.py`：真实私有 CA 握手通过；未知 500 与错误 ACL 不得假绿两项失败。此处 ACL 方法宽松应答仅用于隔离故障，不是官方 API 方法正例。
- `target/review-r13g/terraform/{validate,console}.log` 无诊断错误。
- 许可脱敏只读证据 `docs/coordination/fixtures/r13g-coder-capability.json`，由新的隔离真实浏览器上下文读取，没有修改账号/许可/模板。

只给原 W3 [R13H 提示词](../coordination/workers/R13H-W3-free-publisher.md)。W1/W2/W4 暂停，不新开，不重复身份/门户/整包 SHA。Home 仍未就绪，既有任务、预算及全部数据保留。
