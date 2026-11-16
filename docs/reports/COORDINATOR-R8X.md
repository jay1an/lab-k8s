# R8X 统筹验收：单项全部通过，最终部署剩 W3 三项

日期：2026-11-16（新加坡）。产品合成点 `2a42ba9`，中央分支
`integration/review-round6-closeout`，定位 `coordination-round8-bundle-review-v1`。
统筹只合并、审查、运行独立检查及修改协调/QA文件，没有代写产品修复。

| worker | 原提交 | 中央提交 |
| --- | --- | --- |
| W2 | 1a35b8f、1aeb605 | cfdcd8e、de930e4 |
| W3 | 154e9ce | 2a42ba9 |

## 本轮已通过

| 检查 | 结果 | 本机证据（target，未入 Git） |
| --- | --- | --- |
| 执行路径/来源/跳转/409/TLS/官方配置 | **11/11** | review-round8p/execution-d49b3b29/review.json |
| 跨产物/发布完整协议/实际路由 | **18/18** | review-round8j/platform-8bc1a050/review.json |
| 既有输入/登记/准入范围 | **21/21** | review-round8/inputs-3da89ac3/review.json |
| 回滚顺序 | 通过 | check-rollback-order.sh |
| Python编译、diff格式检查 | 通过 | 本轮运行 |

W2 的实际 --apply 已跑完上传→版本→job succeeded→发布→回读→成员拒绝且字段未变→
结果文件，真实工作区 tar 仍含 799 行 main.tf 和 helper/Kubernetes 接线。来源根默认使用
当前共同 checkout；跨 origin 跳转在实际初始请求之后被明确拒绝，外部目标请求/token 均0；
客户端409在创建Coder用户前失败关闭，fresh创建两名OIDC身份正例保留。

W3 的最终 OIDC patch 真正合入；固定官方 v2.38.7 --write-config 解析得到 signup=false、
三个独立 scope；错 CA、错私钥、无 TLS 时均拒绝且 admission 旧目标删除；缺私有输入/镜像
来源的原反例也拒绝。Caddy同源分流、候选discovery/其它realm/admin边界和既有scope通过。

QA适配了W2管理客户端接口：bootstrap现在直接使用httpclient，不再有旧call函数；publisher
需初始化生产CLIENT。跳转检查同时要求初始目标确实命中1次、显式Refused、第二origin命中0，
避免用AttributeError/未发请求假通过。其余判据未放宽。

**W1、W4及W2本轮指定主流程关闭，不再给他们重派旧任务。** 未重跑未改动的旧Go/浏览器
全套。本轮没有正式集群/数据库/NFS/镜像/网关变更。

## 最终部署清单仍有三项未通过

独立新增 `scripts/review/r8x-joint-bundle-probes.py`，复用本轮execution的实际producer布局，
明确使用合成外部镜像/对象证明，没有任何cluster写或真实Secret值。

先给出完整合成输入，渲染 **exit0**，排除“总是拒绝”的假通过；再独立修改输入/核对最终
网络规则。结果 **1正例通过、3项失败、1项待现场验证**，证据：
`target/review-round8x/joint-b51f9194/review.json`。合成stage-A文件绝不可用于部署。

1. **已有 Secret 的证据不检查 key。** `--existing-objects` 里把 coder-secrets 的keys改成
   仅 `[wrong-key]`，没有 postgres-url/policy-provisioner-token，仍 exit0、写stage-A.yaml。
   bundle内的Secret key有检查，但已有对象只比较kind/ns/name就跳过。应要求证据包含实际
   key清单并检查引用字段；缺失/错误必须阻断，不能要求输入明文secret。
2. **早期输入错误留旧包。** 先独立成功生成stage-A，再用同out目录指定不存在的sources：
   exit2，但stage-A.yaml仍在，PLAN也仍是上次成功结果。旧文件删除在文件校验后面，
   因此“任何失败都清旧包”的报告不成立。阶段A/C及full等同类入口需要一致处理。
3. **网关到 Policy public8099 没有放行规则。** 实际stage-A含Coder/Portal/IdP网关规则，
   没有Policy的对应规则；W2的lab-policy-ingress仅允许8100。按当前host Caddy跨节点
   NodePort30082方案，无法据此声明公开Lab API通路已准备好；须合入匹配真正Policy Pod标签
   的精确网关来源/8099规则，联合窗口再核对Calico/NAT后的实际源地址。不要泛开8100或整个LAN。

网络检查是**最终文件的显式规则检查**，不是现场连通性实测。Kubernetes NetworkPolicy
规则取并集，并存在同节点流量例外；节点转发/NAT还会影响观察到的地址，不能只看某一条
策略就宣布网络已放通或被阻断。[Kubernetes官方说明](https://kubernetes.io/docs/concepts/services-networking/network-policies/)

初始临时静态检查把“Coder到HTTPS issuer无显式443规则”直接判失败，判断过强；核对同
节点例外后已改为**待现场验证**，不作为产品失败。当前Coder本地PV在控制节点，实际DNS/
证书信任/host路由/CNI行为仍待联合核验。最终采用上述b51f9194结果，临时cf1de852不作
最终判定。Policy项只检查所约定跨节点网关所需显式规则，不冒充已抓包证明丢包。

## 发布约束与后续

只继续原 W3，具体提示词见 [最终清单三项收尾](../coordination/workers/R8B-W3-bundle-closure.md)。
不新开worker，W1/W2/W4暂不派工，不重复已经通过的11/18/21。

操作文档阶段C还须显式复用阶段A的`--tls-dir target/certs`，避免默认生成另一个CA；这是
同一证书链交接说明的同步，不能因单项证书有效便认定运行中的Runtime信任它。

代码审查补充：W2 exporter的`--source-root`覆盖只更新ROOT，FILES仍在导入时初始化；
本次共同发布使用已验收的**默认当前checkout**，不使用这个可选参数。若将来启用该参数，
须修复文件来源与source_commit映射后另验。当前默认主流程的通过结论不覆盖此可选路径。

尚未具备现场部署条件：真实镜像摘要/导入、私有输入、候选DNS/正式TLS、从零管理/RO token
初始化顺序、真实registry/Home硬限额等仍是最后联合步骤；不能用本机synthetic通过代替。
准备完成并经用户明确进入联合窗口后，再做新PG/IdP→两测试身份→CPU创建/拒绝→一张T4，
核对Pod、Namespace配额与Policy账本三方证据。用户此次“验收”没有授权现场写。

当前 cand-d0a92463f0/4320 保持原预览与原TTL（2026-11-16 21:26:39 SGT），本轮未改/未重启。
旧服务保持退役，数据/卷/备份保留。
