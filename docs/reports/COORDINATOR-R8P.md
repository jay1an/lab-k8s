# R8P 统筹验收：W1 修订通过，仅 W2/W3 继续

日期：2026-11-16（新加坡）。中央产品合成点 `4364af1`，分支
`integration/review-round6-closeout`，定位 `coordination-round8-execution-review-v1`。
本轮没有产品代修，统筹只合并、运行独立反例与补充协调/验收文件。

| worker | 原提交 | 中央提交 |
| --- | --- | --- |
| W1 | ae8798a、f38793b | e610886、ea027aa |
| W2 | 317e150、4e4918b | 3c0f6d0、c957773 |
| W3 | 0927388 | 4364af1 |

## 本轮已关闭的项目

| 检查 | 结果 | 本机证据（target 下，未入 Git） |
| --- | --- | --- |
| 原有输入/登记/两 UUID 范围 | 21/21 | review-round8/inputs-de2c8e6c/review.json |
| 上轮 registry/路径/初始额度/准入覆盖 | 11/11 | review-round8f/readiness-59c80aef/review.json |
| 适配后的跨产物回归 | 16/18 | review-round8j/platform-417b8648/review.json |
| 新增执行路径、官方配置和 TLS 反例 | 2/11 | review-round8p/execution-52fdbe15/review.json |
| 回滚顺序 | 通过 | check-rollback-order.sh |

W1 本次 PG Service/DNS、已验证路径到实际 PG 输出、executor schema、未知 UID 的 plan-only
无半包四项均通过。本轮不再给 W1 开新修订；真实 registry/硬配额/存储执行输入和最终镜像
打包仍待共同发布阶段，不能把示例变成真实注册证据。

W2 的 ready→pending 降级清掉旧激活 SQL，通过；真实上传包有 799 行现有 main.tf，包含
external/helper/Kubernetes，不再是空 terraform_data。W3 的实际来源路径、逐组件 kind、
镜像占位符拒绝、非空 CA、同源 Portal/Policy 路由、候选 discovery 和其它 realm/admin 拒绝
都通过；回滚顺序已保留 Runtime/Policy 观察至 released，不再重复派这些旧项。

W4 上轮真实浏览器 12 项与新异常提示已过，代码本轮未变，不重跑/重派。当前用户预览未
升级本轮源码；候选 cand-d0a92463f0/4320 保留到原 TTL **2026-11-16 21:26:39 SGT**。

## 仍未通过的实物问题

### W2：真正执行的路径

1. **发布脚本上传后立即崩溃。** 用本机有限合成 API 提供正常上传/版本响应，真正运行
   --apply；tar 正确，但 exit 1，首个 job 轮询前 `tv[job][id]` 抛
   `TypeError: unhashable type: 'dict'`。后续还有 `tv[id]`、`template[id]` 等同类未加引号
   字典取值。dry-run 没有执行这些行，不能证明发布完成。需要跑到 poll/readback/member
   拒绝及最终结果文件，而不是仅“打包通过”。
2. **读取了别的工作树。** publish_template.py 和 export_manifests.py 的 ROOT 都固定为
   `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`；从中央共同 ref 执行时仍读 worker
   文件，无法证明构建来自验收版本。应从脚本位置确定当前 checkout，或使用经核验的显式
   来源根。W3 也要真正消费此输出和 hash/ref，不能只看路径存在。
3. **新管理客户端仍跨 origin 发送 token。** 本机两个不同回环端口，用 302 把输入 API
   origin 跳到未登记目标：bootstrap 与 publisher 均实际触达第二端口，且该端口收到本次
   随机合成管理 token。无真实凭据/外部请求。必须把已验证的精确来源/逐跳检查落实到这
   两个新 helper，不能只保留在旧 auth5 实验客户端。
4. **409 被无条件当成功。** 合成客户端返回“已有但配置不同”的 client 409，初始化仍
   exit 0 并创建两名 Coder 用户；并未回读 secret、redirect、realm 归属。新 secret 还会
   在验证前写出。应拒绝冲突或经受控回读精确确认，重复运行不能覆盖可用 secret 导致失配。

新建 realm/client/users→两名 OIDC Coder 行的有限协议正例通过，但它不证明真实 Keycloak/
Coder/TLS 接线。管理凭据的取得、精确 RO token 签发和跨 namespace 投影仍需可运行的
初始化顺序；目前文档“给 token 后继续”不是从零启动流程。

### W3：最终配置和证书仍未闭环

1. **官方 Coder 实际解析仍允许注册。** 对最终 Coder 片段的公开环境变量运行固定官方
   v2.38.7 `server --write-config`（此选项在启动/数据库初始化前返回）：exit 0，但
   `oidc.allowSignups=true`，`scopes=["openid profile email"]`。`CODER_DISABLE_SIGNUP`
   不是 OIDC 的关闭开关；应为 CODER_OIDC_ALLOW_SIGNUPS=false，scopes 应按官方数组格式
   解析成 openid/profile/email。W2 现成 OIDC-only patch 参数正确，W3 的“等价配置”不等价，
   且 client secret 引用也不同；最终须真正合并同一输入。
2. **CA/私钥错配仍输出可执行文件。** 生成两套本机 serving 证书；A 的 tls.crt 配 B 的
   ca.crt 或 tls.key，render-pilot 均 exit 0，仍写 pilot-admission.yaml。当前只查 SAN
   子串和 CA 非空，没验证证书链/密钥匹配。正常同套证书是通过的正对照。还应核对精确 SAN
   和有效期，而不是接受包含该域名的其它 SAN。
3. **失败仍遗留旧准入文件。** 同一输出目录先成功，再改为不存在的 --tls-dir，第二次
   exit 1，但上次 pilot-admission.yaml 留在原位。早期解析/参数失败也须去掉可执行目标或
   拒绝复用输出目录，避免把旧文件当成本次产物。
4. **缺 Namespace/Secret 还可能绿色。** 用实际 producer，仅对镜像字段替换为明确标记
   的合成固定摘要，补本机 Runtime token/TLS，并为 Policy 补一个合成 SA 以隔离它原有的
   required-kind 缺口：最终 **42 对象、exit 0，写 stage-A.yaml**，却缺 lab-candidate-r8
   Namespace，以及 PG/Coder/IdP/Policy 所需 10 个 Secret 引用。纯摘要字符串也没有真实
   来源证明。这份文件只用于反例，绝不部署。需要私有输入/已有对象证据的显式入口、引用
   及 key 校验，缺一项明确阻断；同理核对最终 NodePort/NetworkPolicy 是否真的被合入。
5. **W3 自述尚未消费 W1/W2 本轮提交。** 现在统筹已把所有产品合到 `4364af1`，不用再
   等旧生产者；下一次直接在共同版本使用 W1 实际导出和 W2 最新输出。初始命令仍把 TLS
   Secret apply 到未创建的 Namespace，网络覆盖与初始化阶段缺项仍需补齐。Secret 在静态
   PG 文件和生成输出中的引用名称不完全相同，应由最终实际输出生成 required-input 映射，
   不混用两套名字。

## 验证边界及下一步

新增反例全是拥有明确归属的本机临时 HTTP/TLS 文件，没有 cluster apply/server-dry-run、
真实账号/库、root、NFS/配额/导入或正式网关变更。官方 --write-config 仅解析环境，不启动
Coder。临时服务、进程均在本次检查结束时停止；秘密输出只在 0700/0600 忽略目录。

脚本改动是适配真实接口并增强缺陷判据：给新版 publisher 提供 --outdir/--template-dir/
member token；路由用三个独立上游覆盖 30080/30081/30082；分别验证 tar 和完整执行结果；
读取最终 ConfigMap/envFrom 并使用官方解析器。没有通过忽略失败或用文本包含替代行为检查。

本轮继续 **原 W2 和原 W3**，不新开 worker，W1/W4暂不派工。入口见
[执行路径定点修订](../coordination/workers/ROUND8-EXECUTION-FIXES.md)。最终所有未通过项
关闭后再冻结发布 ref、完成镜像/私有输入的联合部署材料；目前不进入真实集群。
