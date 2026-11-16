# R8统筹验收：已合成，未通过部署与完整退出验收

2026-11-16（新加坡）。读取四个原worker工作树的实际提交并合成到中央分支，产品合成点
`f0602b0`；完整审查定位`coordination-round8-review-v1`。本轮只审查/本机验证，没有新集群
写入、root、镜像导入或部署。旧平台仍按[退役记录](COORDINATOR-LEGACY-RETIREMENT.md)
停运，卷/数据备份与当前4302候选保留。

**结论：本轮是部分准备交付，尚不是可执行的完整集群包；单一OIDC后端配置与完整退出
也未完成。** 继续原W1–W4定点修订，见[修订任务](../coordination/workers/ROUND8-FIXES.md)，
不新开worker、不重跑旧R6/R7矩阵。统筹未代写产品修复。

## 已读报告与合成

用户给W1的`W1-R6C.md`是历史报告；同工作树另有真正本轮的`W1-R8.md`，两份均已核对。

| worker | 原提交 | 中央提交 | 本次实际交付 |
| --- | --- | --- | --- |
| W1 | b9e62f5 | 1ba6706 | 镜像盘点、新库/Home准备文档和已校验runtime pack |
| W2 | e672b4c / 6b3d0f8 | c3be3b9 / e033552 | 集群身份输入/seed/登记校验与Policy清单调整 |
| W3 | d62b58f | a5ede48 | 有限范围准入渲染、静态检查与联合步骤草稿 |
| W4 | e90d51b / ba58a76 | 6169020 / f0602b0 | 直达OIDC、退出按钮/本地失效、浏览器程序与报告 |

worker报告中旧平台/4190“保持运行”的描述早于退役，不能作为当前现场事实；后续使用中央
退役记录更新。保留历史报告原文，不改写已发生的验证结果。

## 已通过的检查

- W1 `/home/jay1an/coder/target-r8b/pack`用实际构建器`--verify`退出0，manifest/file/provider
  校验无问题；其来源仍是`19b8c30`，不是最终共同发布ref，`built=false`也不代表已制镜像。
- 中央前端类型检查退出0；只跑受影响session/identity-config/identity-preview三个文件，
  **24/24通过**。这些原检查不足以覆盖下面新增反例，不重复全套历史68项。
- 离线输入检查中，初始未知身份拒绝、合成完整输入、合法登记、无UUID/重复UUID拒绝、
  双UUID渲染及原静态基线等正负对照通过。
- 实际浏览器：成员与管理员直达本次中文IdP并返回，同一Coder/Lab UUID；Coder logout
  后两`/me`均401；另一隔离浏览器中的管理员仍200，未串号或被退出。

## 必须补齐的问题

### W2：配置、服务启动与阶段交接

1. 当前实际4302后端`authmethods`仍是password/github/oidc全部enabled。W4绕过多选页不等于
   后端关闭这两种登录。W2 R8未包含OIDC-only启动/维护恢复步骤，也未实现退出回跳。
2. `lab-policy.yaml`去掉envFrom后没有增加数据库URL、Coder URL/token、CSRF及分角色服务
   token等必要Secret引用。main.go首项就要求DATABASE_URL；仅补digest仍无法启动。
   用明确标注的合成digest格式替换镜像后，`audit_deploy.py`错误返回0，漏检缺失输入；
   它又把存在DATABASE_URL键直接判作literal，修成valueFrom后同样需要改审计判断。
3. 阶段交接存在循环：已有两UUID但模板尚未发布时，验证器强制模板/版本先存在，返回1，
   不生成W1 Home/W3准入输入；模板发布又要求Home先Ready。需要按阶段交出可用的部分
   输入，不能填假模板UUID绕过。
4. 来源/ACL/seed校验不完整：不同来源的callback、issuer带userinfo、额外AllowedOrigin、
   排除member的模板配置均被接受；用户名单引号也可进入未转义seed SQL。规范化/类型、
   精确来源与账号标识约束须在渲染前校验，或使用正确SQL参数/字面量处理。
5. `registration_check.py`会接受外层与binding同时缺workspace_id，以及不一致build_id；
   目前只检查build非空。它是离线登记检查缺陷，**不是已证明现有Policy运行时可绕过**。
6. 新输入只是独立校验/文档，仍缺与旧候选schema/渲染器的明确转换、真实seed/模板ACL/
   IdP部署与公开退出配置接线。不能把几个true配置项当作实际执行证据。

### W3：最终准入文件与回滚

1. `render-pilot.sh`会接受1个或3个UUID，未落实本轮恰好两名已核验用户的范围。
2. 静态检查会接受VAP的`owner-id Exists`（范围变宽），甚至`static-rules.yaml`完全为空。
   需核对3个webhook、2个VAP及binding的数量/名称/一致的精确两UUID选择器。
3. 当前仅生成旁路scoped文件；基础kustomize还包含未加owner范围的原准入文件。需要一份
   实际最终bundle替换对应对象，逐阶段交付，不让操作员自行拼两套互相覆盖的配置。
4. 回滚草稿先删Runtime及webhook/VAP，再停Coder；同时文字声称不关闭保护。应先冻结
   候选创建者并确认受管负载状态，保留失败关闭/数据，再按精确对象回滚，不能留下绕过窗口。
5. B阶段“Coder UUID与IdP subject一致”不成立：二者通过官方OIDC账号关联，不要求字符串
   相等。所有Home/Namespace/额度继续以Coder UUID为主键。
6. 缺最终PG/IdP/Policy/Portal与实际网关/网络接线；清单仍假定不存在的ingress-nginx来源，
   host Caddy也不能仅靠把上游写成ClusterIP DNS就声称可达。缺项应在离线包中明确阻塞，
   但可先生成无需UUID/模板的基础服务阶段，不等待后续身份才准备第一阶段。

### W4：完整退出与真实页面状态

1. 独立浏览器复验了worker所报阻塞：IdP end-session显示无效回跳，无法返回退出页；
   再点登录不出现密码页，自动回到门户。W2需实际登记client退出回跳并提供新活handoff。
2. 新复现：仍有有效Coder/Lab会话时直接访问`/lab/signed-out`，页面无条件显示“已退出登录”，
   两API同时200。退出页需根据实际会话/退出流程状态显示，不能用静态路由作为完成证据。
3. 公开退出配置校验接受任意HTTPS issuer+对应endpoint、原始空userinfo；已发布的runtime
   配置非法时还会静默回退构建配置。需明确可信来源/环境与失败关闭规则，补真实反例。
4. logoutLocal在配置/IdP探测成功后才调用；中途失败的缓存/跨标签与晚到请求仍需补可靠
   状态处理。Provider中在旧getMe返回时会清除expired标志，不能只靠组件卸载声称已防竞态。
5. 新增故障浏览器脚本没有真正读取/校验handoff或确认输入密码前的IdP来源，fixtures
   权限也未检查；应复用已过的凭据边界校验，不为故障测试另开旁路。

### W1：把准备文档变成可合流的操作输入

1. 当前新增主要是README/示例；新候选PG/三库角色/凭据引用/Retain卷/恢复与容量约束还
   没有一份可离线渲染的完整输入。Home示例也不是现有storage工具可直接消费的配置，
   需给出明确转换/输出和能在未知UID时失败关闭的程序，而不是让操作员临时改字段。
2. `acceptance.md`的示意命令缺必要参数/真实输入；NFS apply的`--execute`、两个用户/
   public卷及回执路径、数据保留的回滚次序应完整可审阅，默认只计划。
3. runtime pack自身可复用；按相关源码hash判断哪些需要重建。准备确切的服务镜像/运行
   来源、Dockerfile/用户态构建或最后导入操作，区分OCI manifest digest与文件SHA。
   与W2/W3/W4合流后再冻结最终共同ref；不因每次文档提交重编四个没改的Go二进制。
4. 新数据库/验证目录容量必须显式核验；禁止再在既有业务Pod的受限tmp做恢复演练。

## 独立证据与复现

| 检查 | 证据（忽略target） | 结果 |
| --- | --- | --- |
| 输入/登记/部署/范围反例 | `target/review-round8/inputs-8e839f93/review.json` | 8通过 / 13未满足 |
| 退出配置纯函数（不联网） | `target/review-round8/logout-config-skRgLg/review.json` | 2通过 / 3未满足 |
| 实际浏览器 | `target/review-round8/browser-independent-yVSCpF/review.json` | 4通过 / 3未满足 |
| 实际authmethods | `target/review-round8/authmethods.json` | 三认证仍启用 |

对应`python3 scripts/review/r8-pilot-input-probes.py`、
`node scripts/review/r8-logout-config-probes.cjs`和`node scripts/review/r8-auth-browser-review.cjs`。
前两者只用合成数据；浏览器脚本只在严格核验的本次candidate/私有fixtures上操作新隔离
context，不接触用户既有标签页，不输出密码/code/state。修订接口后可适配探针，但保留
行为判据，不能把错误接受改成通过。未满足场景数不等于独立缺陷数。

首次浏览器run `browser-independent-RWxMHV`在后台页交互阶段遇CDP timeout，仅前三项
执行，不能算完整结果；上下文已关闭。统筹改为把自己的测试页置前并用DOM点击后，第二次
完整跑完上表7项。没有提高超时掩盖产品失败或修改产品源码。

## 下一步

先让原W2补后端与阶段契约；原W4可并行修页面状态/检查，真实完整退出等W2新候选。
原W1/W3可并行准备各自生成器，统一消费同一份输入与合成ref。统筹复验后才定最终产物，
再进入用户与统筹的实际集群试点操作；本轮报告不构成新部署授权。
