# W3 R50 第十一轮 · 已绑定卷撤权时的代次判断

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `faf3f868` |
| 源码提交 | `ca5f40c4` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-11.md` |

只改 `services/lab-runtime/internal/offboard/offboard.go` 及对应测试，另写本报告。
未改中央、其他工作树、真实集群、NAS、账号或生产凭据。

## 修复

问题：W1 第 1 代创建并绑定的 PVC 保留 `lab.example/generation=1`，Policy 与
namespace 在撤权事件后为代次 2；`verifyRealVolume` 原先要求两者相等，导致已确认的
同一卷无法停机/暂停。

修复：

- 明确区分两种代次：
  - **卷创建代次**：W1 PVC 的 `lab.example/generation` 注解；
  - **当前撤权事件代次**：Policy `exchange.generation` 与 namespace 的
    `lab.example/exchange-generation`。
- Policy 与 namespace 的当前撤权代次仍必须**严格相等**；其 PVC UID、volume handle、
  storage-id、claim、phase 也必须与真实 PVC/PV 和 Policy 一致。
- 创建代次独立校验为 `1 <= creation < revocation`：接受第 1 代卷在第 2 代撤权，
  也接受多次身份状态变化后的旧创建代次（例如 1<4、2<3），不机械要求 `current-1`。
  未来代次、等于当前撤权代次、零/缺失代次均拒绝。
- 保留写前 `confirmWrite` 重新读取 Policy、namespace、真实 PVC/PV 和 lease 的检查；
  owner、storage、namespace、PVC UID、PV claimRef UID/name/namespace、CSI driver/
  handle、Retain、容量等证据任一缺失或替换即不写。
- 保留 `full_account_disabled` 语义：全账号禁用才按 UUID suspend 并回读；仅交换盘
  撤权只 stop，不暂停账号；重放不重复写。

### 最小跨模块契约

当前现有证据只提供“当前撤权代次 + PVC 创建时代写入的创建代次 + 真实 PVC/PV UID/
handle 锚点”，没有 W2 历史代次或明确的 `volume_generation` 字段。本轮据此执行
`1 <= creation < current` 并通过真实卷锚定，不能从单一当前行证明任意更低代次一定
曾是 ready 创建代次。若需要更强的独立证明，最小契约是：

- W2 在 desired exchange 中显式提供卷创建代次（如 `volume_generation`）或可核验的
  代次历史，并保证 generation 只在状态变化时单调增加；
- W1 只在该创建代次写入 PVC 的 `lab.example/generation`，之后不得改写；
- 当前撤权代次必须严格大于该卷创建代次，且 namespace/Policy/真实 PVC/PV 的 UID、
  handle 与 owner 一致。

在当前契约下，本轮实现不会把未来/缺失代次或已换卷的证据当作当前授权。

## 验证

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH
export GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./... -count=1)
git diff --check faf3f868
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh --lifecycle
bash /home/jay1an/coder/development/scripts/review/r50/combine.sh
```

结果：

```text
go test ./... -count=1                 PASS
git diff --check faf3f868               PASS
pilot.sh                               PASS
pilot.sh --lifecycle                   PASS
combine.sh                             PASS
```

新增/保留的 offboard 测试覆盖：

- `created-1-revoked-2`、`created-1-revoked-4`、`created-2-revoked-3` 正例；
- future / equal / zero / missing creation generation 负例；
- 换卷、Policy/namespace/真实 PVC/PV 字段缺失或冲突、错误 owner、缺失 PVC/PV；
- 写前换代、写前失租；
- 全账号禁用 stop=1 suspend=1、仅交换盘撤权 stop=1 suspend=0、重放不重复写；
- 多工作区、旧 Pod、挂载重建、DAV/bootstrap 遗留、重启续作、并发、退避。

按中央复验方式在临时组合树运行 `scripts/review/r50/joined09.py`（使用 W1 生成的 PVC、
真实 W2 Policy 投影、模拟 Kube/Coder）：

```text
TestJoinedReplacedVolume ... PASS
TestJoinedDisabled ... stops 1 suspends 1 ... PASS
TestJoinedBoundBeforeDisable ... PVC created at 1 policy now 2; stops 1 suspends 1 ... PASS
PASS isolated Keycloak realm, synthetic subject
PASS Policy projection ready / revoked / revoked
```

## 未测边界

- 未连接真实集群、真实 Coder、Longhorn、NAS 或真实账号；未实际执行 stop/suspend、
  加载真实凭据或发布。
- 真实 W2 历史/创建代次没有独立接口；本轮按上述最小契约校验当前撤权代次、PVC 创建
  代次和真实卷锚点，不声称能证明所有历史代次的语义。
- 真实 Coder 的 `UserStatus`、`SuspendUser`、stop transition build ID 和真实 PVC/PV
  生命周期仍需现场确认；W1/W4 边界修复及正式部署由统筹统一复验。

## 回退

撤销 `ca5f40c4` 及本报告提交即可回到 `faf3f868`；默认关闭时无行为变化。若现场已执行
stop/suspend，保留 PVC/卷/Home 与现有全局状态，按授权流程恢复或重新开启；不能修改
PVC 代次注解、删除卷或伪造 `full_account_disabled` 作为回退。
