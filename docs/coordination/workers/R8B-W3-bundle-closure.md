# 原 W3：仅修最终部署清单的三个剩余问题

继续原 `/home/jay1an/coder/worktrees/w3-round6-joint`、原分支，不新开worker或分支。
中央共同定位 `coordination-round8-bundle-review-v1`，产品`2a42ba9`，已经合入最新W2和W3。
先读 `/home/jay1an/coder/development/docs/reports/COORDINATOR-R8X.md`。
W1、W2本轮主流程、W4已经通过；旧11/18/21全绿，不重写它们、不重跑旧身份/Go/浏览器全套。

你只改自己的 platform/network/render脚本和操作文档，交W3-R8B.md。核心是同一最终文件：

1. **existing Secret证据必须核对key。** 现在 --existing-objects 仅kind/ns/name命中就当满足。
   用显式keys列表记录已核验对象的实际key（不含明文value），与最终env secretKeyRef、volume
   items逐个核对；缺证据key/错key/命名空间不符均阻断。只有bundle内Secret检查key不够。
   正常完整证据仍应通过；仍不自动读取集群Secret。
2. **所有失败路径不能留下旧可执行文件/旧绿色PLAN。** 已成功生成stage-A，再指定不存在
   的sources，当前exit2但旧stage-A和旧绿色PLAN还在。把输出生命周期安排在早期参数/来源
   校验之前；明确处理已确定的out/stage，失败文件与结果元数据一致。顺查A/C与pilot full
   同类出口，保留正例和正确已过的admission TLS拒绝。不能删除整目录或其他运行的产物。
3. **实际最终bundle补Policy public入口。** network/pilot-network.yaml已经有Coder/Portal/
   IdP，没有Policy；W2的lab-policy-ingress仅放8100，NodePort30082只是Service不等于
   网络放行。合入一个匹配真正app.kubernetes.io/name=lab-policy的8099 ingress规则，从
   已约定host网关精确来源/显式输入放通；8100只保留原内部角色消费者，不放整个LAN或任意
   来源。联合操作说明核验NAT后的源IP，不把静态分析称为真实连通成功。

同期只同步说明：JOINT-OPS阶段C命令显式用阶段A的同一个 --tls-dir target/certs，
保证运行中的TLS Secret与3个caBundle相同；不重新生成另一个CA。Coder HTTPS issuer的
DNS/CA信任/hostNode/CNI例外记联合验收项，不因无显式443规则就断言实际被拒，也不要
关闭TLS校验来过关。现有真正生效的OIDC-only patch、Caddy三分流、回滚顺序保持。

独立复现：先把中央 `scripts/review/r8p-execution-probes.py` 和
`scripts/review/r8x-joint-bundle-probes.py` 原样复制到自己现有工作树的 scripts/review/
（不改判据），在该工作树运行前者，取得本次execution目录。ROOT根据脚本位置确定，
不要直接调用中央绝对路径去验证另一份产品。然后运行：

```sh
python3 scripts/review/r8x-joint-bundle-probes.py \
  --execution-fixture /home/jay1an/coder/development/target/review-round8p/execution-d49b3b29
```

路径应换为你本次同checkout的目录（脚本刻意拒绝另一个checkout的target）。当前最终证据
在中央 target/review-round8x/joint-b51f9194/review.json。结果1个正例、3个失败、1个信息性
待现场项；最后一个不要求凭空变绿。不要修改QA判据；接口变化交统筹适配。

验收要能证明：完整合成外部输入正例通过；wrong-key拒绝；先成功再bad source不残留；
最终8099精确放行但8100不外放。报告列实际生成文件/hash/共同ref和命令结果；合成输入
明确标记，不声称集群已部署。W2默认来源根已过，本轮不使用其可选--source-root。

仍无root/sudo、集群写/server dry-run、真实账号/库、NFS/硬配额、镜像导入、DNS/正式证书/
网关操作授权。旧平台/4190不恢复，数据/卷/备份保留，当前4320/原TTL不改。完成后由用户
通知统筹，不自动发其他会话消息。
