# R8J 统筹验收：身份收尾通过，实际部署包仍阻塞

日期：2026-11-16（新加坡时间）。产品合成点 `c4ae6f5`，中央分支
`integration/review-round6-closeout`。定位标签 `coordination-round8-pack-review-v1`。

本轮已读取、审查并合并四方提交；统筹只修改独立验收程序和协调文档，未代写产品修复。

| worker | 原提交 | 中央合成提交 |
| --- | --- | --- |
| W1 | 6e698c8 | b12b3eb |
| W2 | 256081b、61f3c3b | f82b698、0f7c191 |
| W3 | b27879b | ee31cfe |
| W4 | 4e380c9、1d0a80e | 3ffa88c、c4ae6f5 |

## 已通过、关闭的项目

| 独立检查 | 结果 | 证据（仓库 target 下，未入 Git） |
| --- | --- | --- |
| 旧输入/登记/两身份作用域 | 21/21 | review-round8/inputs-10f45287/review.json |
| R8F 新增输入/初始额度/准入覆盖 | 11/11 | review-round8f/readiness-98ab6394/review.json |
| 退出公开配置边界 | 5/5 | review-round8/logout-config-r0VA0v/review.json |
| 新退出页真实组件 | 6/6、类型检查通过 | src/tests/signed-out.test.tsx |
| 真实浏览器身份、退出、异常和重试 | 12/12 | review-round8j/browser-independent-HyKxEY/review.json |

W1 的 registry 状态、路径/数据库名校验、数据库 PV 冲突修复通过；storageConfig 与新增
executor.json 均被现有配置校验器接受。W2 的初始预算保持 0，未发布模板不启用成员；
W3 两 binding 一对一、webhook 资源/操作语义修复通过。这些项不重新派工。

W4 本轮关闭：成员和管理员均实际 OIDC 登录、Coder 与 Lab 同 UUID；完整退出后两个
API 都 401，刷新仍退出、重登要求密码，另一个身份不受影响。旧完成标记 + 另一个页签
重新登录 + 本页 Lab /me 503 时，标题为“无法确认当前登录状态”；重试后两 API 200，
标题为“当前仍处于登录状态”。截图与接口证据在同一浏览器目录。

浏览器使用 `c4ae6f5` 新构建，真实后端仍为 cand-d0a92463f0 / 2ac1b8a。通过仅限新隔离
浏览器上下文的本机传输提供新静态文件，API、Cookie、OIDC URL 保持真实 4320/53541；
未覆盖现有 4320 dist、未改 handoff、未重启后端、未改浏览器全局代理。验收传输结束后
4302 已关闭。新构建记录：review-round8f/identity-c793e635/build-only.json。

一次初跑 RRnPN2 用正文包含“已退出登录”作为判据，误匹配否定句“不能视为已退出登录”。
已修正验收程序为核对标题；该次不作为产品失败。最终以上述 HyKxEY 的 12/12 为准。

## 实际产物合流发现的阻塞

新增 `scripts/review/r8j-platform-probes.py`。全部仅本机合成数据/临时 HTTP 与用户态 Caddy，
没有集群访问或写入。最终 **17 项：3 个正对照通过，14 个缺陷判据失败**，证据：
`target/review-round8j/platform-66c654f7/review.json`。原 11/21 项通过不代表这份部署包通过。

1. **W1 数据库地址与实际输入不一致。** W1 Service 为
   `candidate-postgres.lab-candidate-r8.svc.cluster.local`，W2 引用 `postgres...`。
   新共同约定明确为 `postgres`。计划目录已验证为 `/data/lab-candidate-r8/probe-*`，
   导出的 postgres.yaml 仍固定写 `/data/lab-platform-r8/...`；该输出没有消费已校验输入。
   未知 UID 的 `--outdir` 路径先写出含占位 UID 的 storage.json，继而异常退出 1；
   应是明确 PLAN_ONLY、exit 3，且不留下运行文件。现有 acceptance.md 也仍引用未生成
   的 `/etc/lab-storage/executor.json`，需要与新输出统一。
2. **W2 激活文件有残留。** 同一输出目录先 ready 再改为 pending/publish:false，两个
   CLI 均 exit 0，但旧正预算 activation_budget.sql 仍存在；必须在降级时移除或拒绝覆盖。
3. **W2 模板发布替换了真实工作区。** 用本机合成 Coder API 截取真正上传的 tar：脚本
   exit 0，但 main.tf 仅两行 `terraform {}` + `terraform_data`，helper 只是字符串，
   没有执行外部校验，没有 Kubernetes 工作区。必须发布已有可信工作区模板并回读实际 ID；
   不能把这种协议 fixture 当试点模板。
4. **W2 身份初始化仍未接完。** 新 realm ConfigMap 未挂载/import，也无 kcadm 初始化
   步骤；bootstrap_identities.py 只创建 Coder 行，未创建 Keycloak 用户、未设置五位密码，
   并硬编码 member/labadmin，与输入中的 r8-member/r8-admin 不符。client secret 如何与
   两端对齐、OIDC-only 前管理 token 如何取得、RO token 如何签发及投影，需要完整初始化
   程序。Keycloak readOnlyRootFilesystem 下的启动写目录、探针也需本机验证。这里是代码
   与配置缺口，不能全部归为“等 operator 输入”。
5. **W3 全平台渲染器没消费实际四方路径。** 默认找不到 candidate-pg.yaml、rendered/policy.yaml、
   deploy/idp-candidate/keycloak.yaml。先临时指定真实生产文件路径，仅补本机合成 token 与
   临时证书后，实际拼出 **39 对象、blockers=[]、exit 0**，但 Policy/IdP/Portal 仍有镜像
   占位符、Runtime 还是 tag。required kinds 算出 skipped 却未使用，且使用累计对象集合；
   单个组件只有 Namespace、声明必须 Deployment 也会写 apply 文件。必须按每组件/最终
   对象校验并默认阻断。此 39 对象是反例文件，绝不可用于部署。
6. **最终接线漏配置。** 上述最终 Coder 只有 `args:[server]`，没有消费 W2 的 OIDC-only
   patch、issuer/client Secret；默认 DB NetworkPolicy 仍指向旧 lab-platform。三个 NodePort
   覆盖未合入最终对象，Policy/IdP/Portal 入口策略仍是不存在的网关命名空间或占位标签；
   Coder egress 未放行实际 IdP HTTPS。Namespace/Secret 先后顺序也需纳入清单，不能在
   不存在的 namespace 里先 apply TLS Secret。
7. **W3 最终准入 TLS 未接。** render-pilot 输出成功，但 3 个 caBundle 均为空，未消费
   同次 serving CA；生成了 Secret 也不能使该 webhook 信任自签证书。必须一条渲染链消费
   相同 TLS 输入，缺失/不匹配时拒绝可执行文件。
8. **W3 路由可实际复现错误。** 用现有 Caddy v2.11.9、临时回环端口和模拟上游加载实际
   路由片段：候选 issuer discovery 返回 403；master realm 的 OIDC 路径反而 200。
   正常候选 OIDC 路径 200、/admin 403 是正对照。主 origin 的 /lab/ 和 Lab API 都被送往
   Coder；Portal/Policy 规则放在额外 lab-candidate 域名，与 callback/AllowedOrigins/退出
   不同源。应在统一 coder-candidate origin 分流、只开放候选 realm 的必要 discovery/登录
   路径，保留真实 Cookie/WS 和明确的 NodePort 防绕过约束。
9. **回滚还会停掉保护与退账观察者。** Runtime 是 `--mode=all`，先 scale 0 再说“准入保持
   在线”、再等它报告 released 不成立；Coder wait 的 app=coder 也不是实际选择器。
   冻结 Coder/真正 provisioner；在受管工作负载处理、真实释放期间保留 Runtime/Policy。
   完全停观察者/拆准入只能在单独的无负载门槛之后。

## 下一步与权限

原 **W4 本轮完成**；不新增 worker。原 W1/W2 先完成各自产物；**W3 必须消费两者本次
提交再做最终合流**，不能继续用 R8 初稿或全 stub 的绿色结果交付。
提示词见 [实际产物修订](../coordination/workers/ROUND8-PACK-FIXES.md)。

本轮没有 root、sudo、apply/server dry-run、真实账号/库、NFS/配额、镜像导入或网关写入。
旧平台保持退役，数据/卷/备份保留。当前身份候选依原 TTL 到 **2026-11-16 21:26:39 SGT**；
4320 用户预览仍是旧正常退出版，本次修复未原地发布。新真实集群候选尚未部署。
