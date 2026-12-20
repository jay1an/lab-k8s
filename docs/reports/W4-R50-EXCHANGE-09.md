# W4 R50 第九轮：单账号撤权、卸载与 DAV 清退

日期：2026-12-20。源码提交 **`1a6a9d9a`**；起点 **`abaf7a33`**。只读参考中央
`af605a6f`、`COORDINATOR-R50-OFFBOARD.md`、
`docs/coordination/workers/r50-exchange-09/README.md`、中央
`scripts/operations/exchange_revoke.py`/`exchange_offboard_trial.py` 及 fixtures。
只改 `deploy/coder-candidate/r50/cloud/` 与本报告；没有改中央脚本、W1/W2/W3、
论文、门户或其他对象，没有真实集群、NAS、正式账号/凭据、发布或推送。

## 实现

### 1. 可注入的单账号撤权编排

新增 `tools/exchange_revoke.py`，独立于中央现场脚本；不导入或执行
`scripts/operations/exchange_revoke.py`。它把既有 `exchange_ctl.py revoke` 接到
完整清退流程，复用中央的重试语义并扩展了证据检查：

- **固定 grant**：`storage_id`、`coder_uuid`、`nc_uid`、`posix_uid`、generation、
  claim、`pvc_uid`、`volume_handle`、namespace、Nextcloud host/root、mount id 和
  `full_account`。任一变化、换卷、跨身份、旧代次重新授权或失去控制均抛
  `Conflict`，停止对不确定对象的写操作。
- **崩溃续作**：`.exchange-revoke.lock` 加锁，`exchange-revoke-<generation>.json`
  原子记录 grant、phase、attempts、confirmed、pending step 和最后错误；同 grant
  可续作，重复投递幂等。默认延迟 `(0.25, 1, 3)` 秒，确认每步有界超时；耗尽后保留
  `attention` 并抛 `RevokeIncomplete`，**失败不自动重新授权**。
- **注入适配器**：`publish_disabled`、`confirm_disabled`、`list_mounts`、
  `delete_mount`、`disable_account`、`confirm_account_disabled`、`retire_dav`、
  `confirm_dav_retired`。每个调用接收 `timeout`；适配器必须自行限制 K8s/HTTP/OCC
  的 I/O。最小权限说明和 namespace-scoped Role 示例写入 README。
- **确认**：`confirm_disabled` 必须返回从 Secret 回读的 auth、期望/就绪副本数以及
  每个副本对旧 Basic 凭据的状态；编排器验证 auth 的 identity、generation、hash、
  禁用标志和全部期望副本的旧凭据拒绝对结果。错误身份立刻 `Conflict`；Secret 投射
  延迟、旧凭据仍 200 或副本未全部更新时只继续有界等待，不删除挂载。
- **顺序**：生成 revoked 代次并保存控制侧快照 → 仅 `full_account=true` 时先停用
  绑定 Nextcloud 账号并验证旧会话 → 发布禁用 auth 并确认 Secret/实际就绪副本均拒绝
  旧凭据 → 立即按 mount id 精确删除并回读 → 清退 DAV Deployment/Service/auth
  Secret → 确认 Deployment/Service/Secret 不存在且没有 Pod 仍挂载
  `exchange-<storage_id>`。**不会先卸载后保留旧凭据**。
- **500 窗口**：全账号场景先使旧会话失效；交换区单独撤销在禁用代次被实际读到后
  同一尝试内立即删除 mount，不等待下一轮。`/healthz` 在 auth disabled 时仍 503 供
  撤权核验，但 Deployment 的 readiness/liveness 改用独立 `/readyz`/`/livez`：
  `/readyz` 接受合法 disabled auth，避免 readiness 摘除或 liveness 重启；确认仍
  逐一验证旧凭据。这样缩短探针引起的额外窗口，而不是用先卸载规避。
- **挂载证据**：仅按 mount id 删除；同名但不同 id、或对本用户/全局可见的同名
  “我的实验文件”视为重建冲突而不删除；其他用户的同名挂载保留。删除后再次精确回读。
- **全账号**：`full_account` 是严格布尔参数，默认 false，须由受信撤权事实提供；只有
  true 才调用 `disable_account`，并要求旧 Nextcloud 会话 401/403、对照用户仍
  200/207。单独交换区撤销不触碰账号、Documents、其他 Nextcloud 功能。
- **DAV 清退和凭据**：`retire_dav`/`confirm_dav_retired` 必须仅按本用户精确对象删除
  Deployment/Service/auth Secret，并回读 `pods_holding_claim=0`；不删除 PVC/PV/
  home/备份。`ctl.revoke_state` 删除活跃控制侧明文凭据；旧 auth Secret 由 retire
  删除。默认保留 generation 快照以支持显式受控回退；可选
  `purge_old_credentials=true` 可在最终下线后清除快照中的旧 auth/控制器凭据，此模式
  为终态，旧代次不可再恢复（不是默认自动行为）。
- **在途上传/旧会话**：DAV 每块检查 generation，禁用后旧上传不发布最终文件；隔离
  测试实际编排中断在途上传并检查无 `.part`。全账号路径验证旧 cookie 会话失效，
  对照用户保持可用。
- 没有调用共享 builder、全局用户清理、`files_external:delete --all` 或中央现场
  脚本。

### 2. 最小权限

README 给出适配器的 namespace Role 示例：只允许本用户 auth Secret 的 get/patch/delete、
本用户 Deployment/Service 的 get/delete、Pod get/list；不含 Secrets list/watch、
其他 Namespace、PVC/PV 写、Pod exec、Deployment/Service 创建或共享 builder 权限。
Nextcloud 只按精确 mount id 执行 `files_external:list/delete`；`user:disable` 仅在
`full_account=true` 时用于绑定用户。Secret patch 必须具备 resourceVersion 条件；
确认必须覆盖所有期望副本。上述是生产适配器要求，生产 K8s/HTTP/OCC 适配器尚未在本
模块内实现，留作统筹接入点。

## 验收结果

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd deploy/coder-candidate/r50/cloud && bash test-local.sh)
git diff --check abaf7a33 HEAD
```

- `test-local.sh`：退出 **0**；Python **32 tests OK**，耗时 **57.321 秒**。
- Go：**18 个测试全部 PASS**；`go vet ./...` 退出 **0**；`gofmt -l` 无输出。
- 隔离 Nextcloud：原有双向写入、refresh、撤权、rollback 均通过；本次同时验证：
  - 交换区单独撤销通过编排器删除 mount，Documents/keep.txt 仍可读，账号未停用；
  - 全账号撤销显式 `full_account=true` 后旧 Nextcloud cookie 会话为 401/403，对照
    `nc-2` 仍为 207，NC-1 的 DAV 服务停止且数据保留。
  - 首次读取 200，显式 refresh **0.250 秒**。
- 单测 `test_revoke.py` **12 项全部通过**，覆盖：Secret 正确/错误身份、Secret 投射
  延迟与旧凭据 200、就绪副本未更新、超时重试/attention 续作、卸载前后顺序、
  同名重建冲突、过期代次重新授权、换卷/换 PVC UID、错误 Secret 身份、control
  用户被影响、DAV 清退不完整、重复幂等、可选快照凭据清除。
- `test_http.py` 新增编排器在途上传测试：auth 禁用后上传中止，无最终文件、无
  `.part`，本地服务在 mount 移除后清退，原文件保留。
- `test_exchange_ctl.py` 新增 readiness probe 被改回 `/healthz` 的拒绝测试；Go
  增加 `/healthz` 503、`/readyz`/`/livez` 200 的 disabled-auth 测试。
- `git diff --check abaf7a33 HEAD` 在报告提交后最终复跑，退出 **0**。
- 按任务未运行真实集群、真实 Secret 投射/端口探测、真实 Nextcloud 或跨工作树
  组合；这些由统筹合流后现场验收。

## 对接与剩余风险

- **对接**：W2 提供明确的 `full_account` 撤权事实和单调 generation；W3 负责工作区
  停止/阻止重建；W1 保留卷和备份。W4 的编排器在全账号/交换区撤销后执行 Cloud
  mount 精确卸载和 DAV 清退。生产 K8s/Nextcloud 适配器由统筹以本模块接口接入，
  必须遵守上述最小权限、timeout、Scope 与 Secret resourceVersion 要求。
- **未测**：真实 K8s 适配器未实现/未运行；未验证 Secret 投射时延、真实 readiness
  探针在 `/readyz`/`/livez` 下的行为、真实 Pod/ReplicaSet 更新与 Pod 不再持卷的
  生产回读；真实 Nextcloud 账号停用和旧 cookie 失效只在隔离实例验证。
- **生产停止条件**：无法唯一确认 mount id、Daemon/控制面失去对象、Secret 身份/
  代次不符、旧凭据仍被接受、所有期望副本未确认、full-account 事实未明确、或
  `confirm_dav_retired` 仍发现 Pod 持卷时，必须保留 `attention`/`Conflict` 并停止，
  不能重新授权或先卸载。
- **快照保留**：默认保留 `snapshots/generation-*` 以支持现有受控回退；其中
  `nextcloud-credential.json` 仍含该代次明文控制器凭据（目录/文件为 0600）。最终
  下线应显式 `purge_old_credentials=true` 清除，或在批准的回退窗口后另行清理；
  不把“默认保留”误报为已删除旧快照凭据。
- **测试数据**：全部使用临时目录、回环 HTTPS、临时 CA、临时 SQLite Nextcloud、
  合成 `nc-1`/`nc-2` 和本地 Service；没有生产数据。

## 回退方式

1. 若只回退本轮实现，`git revert 1a6a9d9a`（再回退本报告提交）；回退不能重新启用
   已撤销凭据，也不能影响已完成的旧代次安全事实。
2. 现场撤销是终态：若已发布 revoked 代次，禁止回退到旧 auth Secret 或重新挂载；
   保留 PVC/PV、`files`、home、Documents、备份，清理仅按已验证的精确对象进行。
3. 若需要显式重新授权，必须把 generation 推进到新代次、重新生成凭据、重新 apply
   `files_external` 并重新取得用户/卷/身份确认；失败不得自动恢复旧会话。若之前
   执行了 `purge_old_credentials=true`，旧快照凭据不可恢复，只能走新授权流程。
4. W1 仍保留卷/备份，W2 仍负责真撤权事实，W3 仍负责工作区停机和阻止重建；W4 的
   Cloud 卸载/DAV 清退不得删除工作区或跨用户对象。
