# W3 R50 第十四轮 · 正式试点资源修正

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `7e66f666` |
| 源码提交 | `5456270a` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-14.md` |

只改 `services/lab-runtime/`、`deploy/lab-runtime/r50-exchange-pilot/README.md` 及本报告。
没有修改 LimitRange 最小值、准入权限、中央脚本或其他工作树；没有操作真实集群、数据库、
NAS、账号或凭据。

## 修复

- 真实工作区 LimitRange 的最低值是 `cpu 100m`、`memory 128Mi`。将 bootstrap 和单个
  DAV 的统一请求改为：
  - requests：`cpu 100m`、`memory 128Mi`、`ephemeral-storage 64Mi`
  - limits：保持 `cpu 250m`、`memory 256Mi`、`ephemeral-storage 128Mi`
- `admission/exchange_bootstrap.go` 的精确请求校验改为 100m/128Mi/64Mi，并保留 limits
  与 security/args/image/volume 校验；`exchange.go` 的 DAV 模板校验加入同一精确资源
  校验，小请求或超额请求都拒绝。
- `project/project.go` 仅把 exchange 管理 Pod 的额外请求预算从 +50m/+64Mi 调整为
  +100m/+128Mi；limits 维持 +250m/+256Mi，ephemeral 预算不变。原 Home init 的
  50m/64Mi 预算、工作区 CPU/内存/GPU/存储预算均保留，不减少工作区额度。
- exchange 仍只增加一个管理 Pod 槽位，bootstrap 和 DAV 共用该槽位；bootstrap 必须结束
  并被清理后才能启动 DAV。README 与测试说明该顺序。
- 同步更新本树 W1/W4 实际样例副本：bootstrap/DAV requests 为 100m/128Mi/64Mi，
  limits 保持 250m/256Mi/128Mi；新增小请求、超额请求、pending/ready 两阶段配额、
  实际 LimitRange 最小值和无 exchange 兼容测试。
- 未调低 LimitRange、未绕过准入、未扩大发布权限、未改变 Home/GPU/普通工作区行为。

## 验证

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./... -count=1)
```

结果：`go test ./...` PASS。定向测试覆盖：

- bootstrap 100m/128Mi/64Mi 正例、50m/64Mi 低请求拒绝、超额 limits 拒绝；
- DAV 100m/128Mi/64Mi 正例、低请求/超额拒绝，含实际 W4 样例副本；
- pending/ready 两种情况的管理预算：工作区满配 24 CPU/96 GiB 时配额仍为
  24100m/24250m CPU、103213432832/103347650560 字节内存，Pods=5；
- `LimitRange` min 仍为 100m/128Mi，与两份管理清单兼容；
- 无 exchange 时原配额（24000m、4 Pods、0 ephemeral 额外项）不变；
- 前轮 offboard、准入、身份隔离、生命周期和所有 Go 包测试继续通过。

## 未覆盖事项与限制

- 没有运行 `scripts/review/r50/minimum14.py` 的真实 `kubectl` 对照：该脚本访问现场
  LimitRange/验收绑定，属于统筹现场验收；本轮使用本树 `limitRangeObject` 与清单副本
  做本地校验。
- W4 当时工作树仍是旧的 50m/64Mi DAV 清单；本轮按任务只更新本树服务和夹具，W4 并行
  更新后才可完成中央组合的真实 100m/128Mi 校验。中央 `pilot.sh`/`minimum14.py` 的
  现场复验由统筹在合并后执行。
- 未在真实集群验证 bootstrap 清理→DAV 启动的实际时序；配额只提供一个管理槽位，
  顺序由发布流程保证，本轮测试验证了预算边界和 README 约束。
- 未操作真实工作区、卷、账号或数据库；未回滚或删除任何现有 PVC/Longhorn 卷/Home。

## 回退

撤销 `5456270a` 及本报告提交即可回到 `7e66f666`，默认关闭和未启用交换区的旧用户行为
不变。正式试点已存在的 PVC/卷/数据不受回退影响；若需要回退资源请求，必须同时保持
LimitRange 与发布流程一致，不能直接删除 Retain 卷或绕过准入。
