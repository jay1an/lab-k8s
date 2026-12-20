# W3 R50 第十轮 · 纠正漏暂停和换卷误停

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `975b6cea` |
| 源码提交 | `ca504d9e` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-10.md` |

只改 `services/lab-runtime/`、`deploy/lab-runtime/r50-exchange-pilot/` 及本报告。没有修改
中央脚本、其他工作树、真实集群、NAS、凭据或用户数据。

## 修复

1. **独立全账号禁用事实**
   - `policy.ExchangeProjection`、`desired.Exchange` 和 controller 投影增加
     `full_account_disabled` 布尔字段；缺失/旧 JSON 解码为 false，不从 phase、user.status
     或组状态推断。
   - offboard 只有 `exchange.full_account_disabled=true` 时才按单一 owner UUID 调用
     Coder suspend，并通过新增的 `UserStatus` API 回读 `suspended`；普通交换区 revocation
     只停相关工作区。`user.status=suspended` 但字段缺失时只记录
     `global-suspended`，不伪造全账号禁用事实。
   - 修复 joined09 的全账号禁用漏暂停：实际 W2 row 进入执行器后现在
     `stops=1 suspends=1`，回读状态为 suspended。

2. **真实卷证据和写前复核**
   - 撤销绑定必须有 Policy PVC UID 和 `pvc-*` 卷句柄；namespace 的 phase、storage-id、
     claim、generation、PVC UID、volume handle 必须与 Policy 完全一致。
   - 读取真实 PVC/PV，核对 PVC UID、owner 标签、`exchange-enabled`/两种 storage-id/
     generation 注解、class/RWX/容量/绑定 PV，再核对 PV claimRef namespace/name/UID、
     Retain、CSI driver、真实 volume handle 和容量。
   - Policy、namespace、真实 PVC/PV 任一缺失或冲突，在执行 suspend/stop 前直接失败，
     不触碰不确定目标。namespace PVC UID/句柄同时被换成 99 时不再发出 stop。
   - 每次 Suspend/Stop 写前 `confirmWrite` 重新读取 Policy、namespace、真实 PVC/PV，
     并检查状态租约仍属于当前 holder 且未过期；世代变化、lease 丢失或证据变化均拒绝
     写入。该检查覆盖“并发换代”和“失租”。
   - 保留每个 workspace 的 owner、workspace ID、build、Pod UID、Coder 最新 build/
     owner 回读验证；不删除 PVC/PV/Home 或 DAV/bootstrap。

3. **测试与夹具**
   - 使用 W2 的真实 projection JSON 副本
     `internal/offboard/testdata/r50_exchange_projection.json`。
   - 更新 fakeKube：支持 namespace/PVC/PV 的 `GetObject`，`newFixture` 提供真实
     PVC/PV 证据；中央 joined09 直接复用 `newFixture`。补充：
     namespace/Policy/真实 PVC UID 与句柄冲突、缺失字段、缺失 PVC/PV、写前换代、
     写前失租、旧 user.status 兼容、W1/W2 projection 解码、全账号暂停回读等测试。
   - 保留前轮多工作区、旧 Pod、挂载重建、DAV/其他 owner、退避、并发、重启续作和
     revoked stop/缩容准入测试。

## 验证

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH
export GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./... -count=1)
git diff --check 975b6cea
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh --lifecycle
bash /home/jay1an/coder/development/scripts/review/r50/combine.sh
```

结果：

```text
go test ./... -count=1                 PASS
git diff --check 975b6cea               PASS
pilot.sh                               PASS
pilot.sh --lifecycle                   PASS
combine.sh                             PASS
```

另按中央复验方式构建临时组合树（W1/W2/W3/W4 当前工作树差异，另存 `/tmp`，不在中央
写入），运行 `scripts/review/r50/joined09.py`：

```text
TestJoinedReplacedVolume ... PASS
TestJoinedDisabled ... full_account_disabled=true active stops 1 suspends 1 suspended ... PASS
PASS isolated Keycloak realm, synthetic subject
PASS Policy projection ready
PASS Policy projection revoked
PASS Policy projection revoked
```

## 未测边界与对接

- 仅本地/模拟验证：joined09 使用临时 Keycloak/PG 和 W2 实际存储层/row，但 Kube 与
  Coder 仍为模拟器；未连接真实集群、真实 Coder、Longhorn、NAS 或真实账号，未实际
  stop/suspend、写 ConfigMap 或发布。
- 真实 Coder `UserStatus`/`SuspendUser`/`LatestBuild` 字段和真实 PVC/PV 生命周期仍需
  现场确认；W4 的 `edges09.py` 以及 W1/W4 边界修复不在本任务范围，仍由统筹联合复验。
- 启动前需配置专用 Coder token、单一 owner/storage、Policy 的
  `full_account_disabled` 事实和 namespace/PVC/PV 证据。full 字段缺失时不会从
  `user.status` 或其他状态推断。
- 执行器不删除任何 PVC/PV/Home/DAV/bootstrap；其写权限仍由既有 controller leader
  租约、offboard 状态租约和 Coder 专用 token 约束。

## 回退

撤销 `ca504d9e` 及本报告提交回到 `975b6cea`，默认关闭时无行为变化。若现场已执行
stop/suspend，只保留 PVC/卷/Home 和现有全局状态，按授权流程重新开启或恢复工作区；
不能删除卷或伪造 `full_account_disabled` 作为回退。
