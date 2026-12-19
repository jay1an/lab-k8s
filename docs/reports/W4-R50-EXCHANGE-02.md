# W4 R50 第二轮：DAV 代次标签与准入联调

日期：2026-12-19。源码提交 **`ccb8ad5d`**；起点 **`6983773b`**；中央只读参考
`aa6daeb4`（R50 组合验收脚本仍归档 `5383b9d2`）。本轮只改
`deploy/coder-candidate/r50/cloud/` 与本报告；未改中央脚本、门户、论文、W3 模板、
R50 第一轮目录或其他工作树，未部署、未推送。

## 根因与修复

中央 [`COORDINATOR-R50-REVIEW.md`](/home/jay1an/coder/development/docs/reports/COORDINATOR-R50-REVIEW.md)
记录 W3 `reviewExchangeDAV` 对 `examples/fixture-nc-1` 返回 403：Deployment 只有
`lab.example/exchange-generation` 注解，Pod 模板标签缺少该字段。W3 在第一轮已
`strconv.FormatInt(info.ExchangeGeneration, 10)` 严格比较 Pod 标签，因此问题在 W4
清单。

本轮：

- `tools/exchange_ctl.py` 的 `_service_spec` 继续用
  `lab.example/storage-id=<storage_id>`、`app=lab-exchange-dav` 作为稳定匹配标签，
  并在 `Deployment.spec.template.metadata.labels` 加入当前可信
  `lab.example/exchange-generation=<十进制字符串>`（例如 `"1"`）。
- 原有 Deployment/Pod 模板 generation 注解保留；Deployment 的不可变
  `spec.selector.matchLabels`、Service selector、DAV 与 cloud NetworkPolicy selector
  均保持 `app` + `storage-id`，没有把代次加入任何 selector；Pod 的额外 generation
  标签不会破坏 Service/NetworkPolicy 的子集匹配。
- `_validate_manifests` 新增检查：Pod 标签、Pod 模板注解、Deployment 注解均为当前
  十进制代次；稳定选择器不得含 generation，且 Deployment selector 必须等于稳定标签。
- `rotate_state` 在推进 auth/generation 时同步推进 plan 中 binding 与 exchange 的
  generation，随后重新生成 Pod 标签；`verify_state` 在无 fixture 的轮换状态上通过。
- `examples/fixture-nc-1/plan.json` 与全部 manifest 由更新后的工具重新生成；样例
  Pod 模板标签现在为 `"1"`，不是只改静态样例。
- 测试新增原始标签、注解、选择器一致性、轮换后 Pod 标签变为 `"2"` 而 selector
  不变、以及错误 generation 标签被 `verify` 拒绝。

W3 现有 `reviewExchangeDAV` 对 `info.ExchangeGeneration` 与 Pod 标签不一致时返回
403；本轮用临时组合树对“当前单据代次 2、示例标签 1”的负例实际执行，确认被拒绝
（见下）。

## 验收命令与结果

按任务命令：

```bash
set -euo pipefail
cd /home/jay1an/coder/worktrees/w4-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd deploy/coder-candidate/r50/cloud && bash test-local.sh)
bash /home/jay1an/coder/development/scripts/review/r50/combine.sh Joint.test_dav
bash /home/jay1an/coder/development/scripts/review/r50/combine.sh "TestR50Combined$"
git diff --check 6983773b HEAD
```

结果：

- `test-local.sh` 退出 **0**；Python **15 tests OK**、耗时 **51.841s**；Go 单测仍在脚本
  内通过（13 个 Pass）；Nextcloud 临时联调：未手工 scan 的首次读取 **200**，显式
  refresh（`files:scan`）**0.244 秒**（目标 30 秒）。
- `combine.sh Joint.test_dav` 退出 **0**：`test_dav ... ok`，样例 Deployment 的
  namespace、storage-id 和 generation 标签均通过中央契约检查。
- `combine.sh "TestR50Combined$"` 退出 **0**：`TestR50Combined PASS`，W3
  `reviewExchangeDAV` 对 W4 原样 Deployment 允许。
- 补充负例（临时组合树，仅测试、不写中央/工作树）：同一示例 Pod 标签为 `"1"`、
  namespace info 的 `ExchangeGeneration=2` 时，`reviewExchangeDAV` 拒绝，
  `TestR50W4WrongGenerationRejected PASS`。
- `git diff --check 6983773b HEAD` 退出 **0**（报告提交后复跑最终检查）。
- 本地 `test_exchange_ctl` 新增 `test_rotation_updates_pod_label_but_not_selectors`、
  `test_manifest_verifier_rejects_wrong_generation_label`，以及既有 choice 断言均已通过。

中央组合使用脚本归档的 `5383b9d2` 和四个工作树已提交 HEAD 的差异；本轮 W4 源码
提交 `ccb8ad5d` 才包含标签修复。W1 工作树当时有未提交的第二轮改动，`combine.sh`
未包含这些未提交文件；它们不参与本轮 W4 标签验证，完整四 worker 联调仍由统筹在
各自提交后执行。

## 对接产物

- [`examples/fixture-nc-1/plan.json`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/plan.json)
  与重新生成的 `manifests/{deployment,service,networkpolicy-dav,networkpolicy-cloud}.yaml`
  （样例没有凭据文件）。
- [`tools/exchange_ctl.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tools/exchange_ctl.py)
  的 render/rotate/verify 输出；Pod 模板 generation 标签是当前可信十进制字符串。
- [`tests/test_exchange_ctl.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tests/test_exchange_ctl.py)
  的标签、选择器和错误代次回归；第一轮 `test-local.sh` 的 HTTP/Nextcloud 测试保留。
- 本报告。

第一轮交付的 DAV 服务、Nextcloud 工具、网络策略和测试不变；默认仍关闭，未运行
真实集群、Longhorn、NAS、真实 Nextcloud 数据库/凭据或任何用户数据。

## 未测范围

- 真实 Kubernetes API/ValidatingWebhook、真实 W3 准入发布身份、Pod/Deployment
  实际创建与标签传播；本轮只验证 W3 现有 Go 准入函数和中央契约。
- 真实 Longhorn RWX/NFS 卷、双节点调度、卷满、备份恢复、跨节点一致性；本轮使用
  合成 PVC/PV 与 mountinfo 夹具。
- 真实 Nextcloud CA/数据库/凭据和正式入口；原第一轮临时 SQLite、合成 `nc-1`/
  `nc-2` 与临时 CA 联调保留，未扩大到正式实例。
- 真实镜像 build/部署、Node 调度、NetworkPolicy 实际生效、真实 cloud Pod 标签和
  W3/W1/W2 第二轮各自的全部联调；W1 当时未提交的第二轮差异不在上述中央组合中。
- 代次轮换后的真实 Pod 滚动重建；本地验证了生成清单标签从 `"1"` 变 `"2"`、selector
  保持稳定和 W3 负例拒绝，未创建/重启真实 Pod。

## 回退方法

1. 代码回退：`git revert ccb8ad5d`（再回退本报告提交）可恢复到第一轮 W4 manifest；
   但 W3 的新 `reviewExchangeDAV` 会因此恢复到缺少 generation 标签而拒绝，不能把回退
   后的 W4 清单与已上线的 W3 准入混用。
2. 发布回退：若需要撤下 DAV，先按第一轮流程删除 Nextcloud external storage、将
   auth/generation 置 disabled、删除本人 DAV Deployment/Service/两条 NetworkPolicy，
   保留 `exchange-<storage_id>` PVC、PV、数据、W1 备份和快照；不触碰 home、公共库、
   论文、或非试点用户。
3. 代次状态回退仅使用显式保存的 generation 快照并须重新满足当前 W2 授权；本轮
   未删除或重建任何 PVC。

依赖不变：W2 提供身份/撤权和单调 generation，W1 提供独立 PVC/PV 观察，W3 提供准入/
配额与工作区挂载。当前报告中的中央组合是提交版本检查，不等同于真实集群上线验收。
