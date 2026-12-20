# R50 第十轮复审

基线 aaf6be42。W1 682a62d3、W2 f7ea5c99、W3 faf3f868、W4 6c29c133。临时组合第九、十轮改动验证，未合流，未开通单账号。

## 结果

- W1 8 项，W2 临时 PG 14 项无跳过，W3 Runtime 全包，W4 Go 和隔离 Nextcloud 等 40 项 Python 测试通过。联合契约 7 项、pilot.sh --server-dry-run 和 --lifecycle 通过。
- 原五项通过。edges09.py 改用独立 ready 锚点，原卷通过，整体换卷拒绝。未知清退证据拒绝，清密钥后完成重放通过。joined09.py 使用隔离 Keycloak、PG 和 Policy 真实投影，模拟 Kubernetes 和 Coder。换卷无动作；W3 原正例在全禁用时停机一次、暂停一次。
- 新增 TestJoinedBoundBeforeDisable 两次失败。用 W1 pending_pvc 生成与真实顺序相同的创建代次 1，模拟 Bound 时只补 UID、volumeName 与状态。W2 真实同步撤权至代次 2，重放仍为 2。W3 返回 real exchange PVC annotations disagree with the revocation binding，stops 0 suspends 0。旧正例把 PVC 创建代次也写成 2。internal/offboard/offboard.go 的 verifyRealVolume 对比了两个含义不同的代次，而 admission/exchange.go 在 revoked 阶段禁止更新 PVC。不能依靠修改旧卷放行。
- 正式只读检查未发现 lab-exchange-longhorn，现有 lab-runtime-workspace 未覆盖 PVC/PV。两个工作区 1/1，Cloud 4/4。未做正式绑定、停机或授权变更。通过预检不代表已部署。仅 [W3](../coordination/workers/r50-exchange-11/W3.md) 需要继续修正。

## 重建本轮组合目录

在中央执行。修正后替换 W3 的结束提交。保留中央实际的 Keycloak、Go 及临时 PG 工具路径。

```bash
set -eo pipefail
export PATH="$PWD/../tools/go/bin:$PATH" GOPROXY=off GOTOOLCHAIN=local
Q=$(mktemp -d "$PWD/target/review-r50-10.XXXXXXXX")
git archive aaf6be42 deploy/platform/exchange_longhorn deploy/coder-candidate/r50/cloud services/lab-runtime services/lab-policy deploy/lab-runtime deploy/candidate-artifacts/r33-gpu-pilot deploy/coder-pilot/workspace | tar -xC "$Q"
for r in 478bf955..682a62d3 9586dd86..f7ea5c99 ac88198c..faf3f868 abaf7a33..6c29c133; do
  git diff "$r" -- deploy services | patch --batch -s -d "$Q" -p1
done
python3 -IB scripts/review/r50/edges09.py "$Q"
python3 -IB scripts/review/r50/joined09.py "$Q"
```
