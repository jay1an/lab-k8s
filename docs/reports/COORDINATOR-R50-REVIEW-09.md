# R50 第九轮联合复审

中央 af605a6f。W1 0c5539d1 / c970e255，W2 1e09f341 / fcbde8a9，W3 cf84307a / 975b6cea，W4 1a6a9d9a / bc7b34d9。临时目录组合四组产品差异，未合流，未开通正式账号。

## 常规检查

W1 7 项通过。W2 exchangesync 和 httpapi 快测通过，命令包编译通过。W3 补齐候选目录缺少的静态策略、R33 装置与正式模板后，全包 go test ./... -count=1 通过。W4 Go 与 32 项 Python 测试通过，含隔离 Nextcloud。早期未装入差异的临时目录结果已丢弃。

## 五个阻断用例

1. W1 原始观察通过。在绑定不变、同名 PVC 的所有观察 UID 与卷句柄一致由 65 换为 99 时，stop_evidence.validate 仍放行。当前只有内部一致性检查，缺少独立授权卷锚点。不能证明日备来源正确。
2. W2/W3 在独立 Keycloak 和临时 PG 使用 W2 新 Syncer、实际存储层及 desired-state 行。停用、重复停用均同步为 revoked 代次 2，full_account_disabled 事实为 true。将真实行经 JSON 交 W3 执行器，Kube 与 Coder 使用模拟器。user.status 仍 active，执行器回报 not-disabled，stops=1 suspends=0。须传递独立全账号事实，不可将所有退组扩大为全账号禁用。
3. W3 将模拟命名空间中 PVC UID 和句柄一起换为 99，保留 Policy 中的 65，仍发出一次 stop。namespaceRevoked 只核对阶段、存储 ID、claim 与代次。真实停止动作前还需要卷和身份一致性证据。
4. W4 _retired_evidence 对 Deployment、Service、Secret 存在性为 null 且 pods_holding_claim=0 的记录返回确认。未知不等于已删除。
5. W4 首次清退并清除旧凭据后，再次执行同一任务在加载旧凭据时抛 Conflict。已完成的任务必须允许安全重放，不能恢复旧凭据。

## 复验

从中央在独立目录重建候选，命令只写新临时目录。使用本机已有离线依赖，joined09 会启动回环 Keycloak 和临时 Unix socket PostgreSQL，结束即清理。W1、W4 边界测试使用合成观察和测试适配器。修复改变输入契约时应同步更新测试所需的正例数据。

```bash
set -eo pipefail
export PATH="$PWD/../tools/go/bin:$PATH" GOPROXY=off GOTOOLCHAIN=local
Q=$(mktemp -d "$PWD/target/review-r50-09.XXXXXXXX")
git archive af605a6f deploy/platform/exchange_longhorn deploy/coder-candidate/r50/cloud services/lab-runtime services/lab-policy deploy/lab-runtime deploy/candidate-artifacts/r33-gpu-pilot deploy/coder-pilot/workspace | tar -xC "$Q"
for r in 478bf955..c970e255 9586dd86..fcbde8a9 ac88198c..975b6cea abaf7a33..bc7b34d9; do
  git diff "$r" -- deploy services | patch --batch -s -d "$Q" -p1
done
python3 -IB scripts/review/r50/edges09.py "$Q" || echo 'edges failed'
python3 -IB scripts/review/r50/joined09.py "$Q"
```

[第十轮任务](../coordination/workers/r50-exchange-10/README.md)。保持正式交换区关闭，待五项回归及正式试点预检通过再试点。本轮没有操作正式集群或账号。
