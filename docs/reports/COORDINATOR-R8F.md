# R8F统筹验收：正常身份退出通过，部署收尾仍未通过

2026-11-16（新加坡）。四方修订已读取并合成，产品点`e637196`；完整定位
`coordination-round8-joint-review-v1`。本轮没有root、集群写、server dry-run或真实库/账号
变更；旧平台继续退役，保留的数据卷/备份不动。

## 结论与进展

**单一OIDC和正常的完整退出已经在新的真实身份候选通过。** W4报告仍用旧4302描述阻塞，
但W2随后交付的新4320已修好服务端配置，统筹直接合流验证，没有因这个时间差重派旧任务。
上轮21个输入/登记/准入反例现全过，退出配置5/5，前端受影响25项及类型检查过。

**整个平台的真实集群部署包尚未就绪。** 新交接输出仍有初始额度/发布状态、存储输入
边界及有效准入覆盖的缺项，实际PG/IdP/路由/镜像清单也未合成。另复现一处异常情况下的
旧退出标记误报；不把正常流程通过扩展成全部故障场景或现场部署通过。

## 合成来源

| worker | 原提交 | 中央提交 |
| --- | --- | --- |
| W1 | 422c8e7 | ee4db0c |
| W2 | 2ac1b8a / 4ca8595 | ba0c316 / a37406e |
| W3 | 03cd267 | 8b50f62 |
| W4 | ae71ec1 / 5d400dc | 49a28aa / e637196 |

## 新身份候选与独立浏览器结果

- W2：`cand-d0a92463f0`，后端`2ac1b8a`，public `http://127.0.0.1:4320`；IdP
  `http://127.0.0.1:53541/realms/lab-candidate`；到期**2026-11-16 21:26:39 SGT**。
- 实际authmethods：password=false、github=false、oidc=true；Coder/Policy/IdP均200。
- W2原handoff保持不变，实际`logout.json`另存于同一0700目录（0600文件）。统筹使用
  W4已有的显式静态配置模式，把这个**真实公开配置**注入独立前端构建，并保留原handoff
  的失效/退役监控；没有伪造退出字段、改Keycloak或覆盖worker源码/旧dist。
- 统筹预览PID2949548，run为`target/review-round8f/identity-36e0a7a9`；源码合成点e637196。
  可供用户看页面，入口与转发方法见[网页验收页](../coordination/PORTAL-REVIEW-R8F.md)。
- 独立浏览器验证：成员/管理员OIDC同UUID；登录态访问退出页不冒充成功；Coder注销后
  两/me401；中文IdP确认后精确回跳，刷新仍确认退出；再次主动登录确实出现密码页；
  管理员亦完整退出/重新要求密码，另一隔离浏览器不受影响。**10/10通过**。

第一次直接访问4320的浏览器run `browser-independent-NFnRnK`为连接拒绝，**未执行认证**：
远端浏览器机器未转发新端口，非产品鉴权失败。之后仅给本次隔离context设置受限HTTP
桥接，经已经转发的旧4302通道只达4320/本次IdP53541；拒绝其他目标/CONNECT，不记录
Cookie、密码或query。测试后桥接关闭，未改系统/日常浏览器代理或恢复旧4302服务。
这属于[Chromium测试context的代理能力](https://github.com/chromium/chromium/blob/main/net/docs/proxy.md)，
不冒充正式网关/TLS验证。所有用户输入密码前都复核精确IdP origin/realm。

## 通过的旧验收项

- `r8-pilot-input-probes.py`按新bundle接口适配调用、给合法登记fixture补查询来源；移除
  数据库Secret再做缺项负例，保留原拒绝判据：**21/21**。
- `r8-logout-config-probes.cjs`：**5/5**，未知HTTPS、空userinfo、外部回跳及非法runtime
  配置均拒绝。前端session/config/preview三文件**25/25**与类型检查退出0。
- W1合法合成输出被现有`storage.config`接受；W3正常full bundle可渲染并校验。
- 没重跑旧R6/R7矩阵或未修改的Go全套，没把独立示例输出当成现场执行证据。

## 仍需定点收尾

### W1：可执行标志与真实部署材料

当前数字齐全即`executable=true`，未要求registry_status已读回；即使状态仍
AWAITING_ROOT_READBACK也返回0。声明已保留的数据库PV `candidate-pg-data`仍不报冲突
（只检查了Home PV），含`..`的路径和不安全的数据库名也被输出为可执行SQL/配置。
这些是生成器和输入边界缺陷，未执行实际宿主操作；现有storage工具仍会对部分坏路径
再次拒绝，不能据此称发生了真实文件越权。

新PG仍只有描述/DDL字符串，没有三库实例、持久路径/PV/PVC/Secret、恢复容量与镜像构建
材料的一套清单。acceptance引用的storage/executor/acceptance文件仍未由同一计划实际
输出。需要让调用链可运行，明确拒绝示例/未核验身份进入执行；最终打包前可按hash复用。

### W2：阶段语义还没有落到seed/发布状态

`publish:false`且仅模板/版本ID齐全时，输出仍是template_published/member_start_enabled=true；
没有Home或准入就绪证据也如此。只有身份就绪的前置seed还直接写入4/8CPU等正预算，
与W3“初始零额度”不一致。需分初始seed与获准后的激活，不能仅在文字中列顺序。

`cluster_inputs.py`尾部重复main定义还保留旧的二元返回值解包，导入后调用与CLI行为不同。
同时缺实际集群IdP/Coder OIDC-only及初始化程序的统一输出；本机Python候选通过不是
生产部署配置已交付。保持已过本机身份链不返工，补这一条集群消费链即可。

### W3：有效覆盖与实际路由清单

新validator确认数量/selector，但两个VAP binding都指向pod策略仍通过，workload策略
实际上不生效；把三个webhook规则的resources改成configmaps也通过，失去所需工作负载
覆盖。合法生成文件未被篡改，未在现场形成绕过；需要校验完整有效对象而非仅非空列表。

NodePort只是联合文档建议，实际Service仍ClusterIP、Policy NetworkPolicy仍只许不存在
的ingress-nginx访问，IdP无部署/公开路径清单，不能按表格假定可连。Runtime基础Deployment
依赖TLS Secret，当前文档却到后面才准备，顺序也须具体落到文件。默认回滚应保留准入，
不能仅scale后不等Pod/控制器停稳就删除保护；运行中的ReplicaSet/StatefulSet也是创建者。

### W4：一项新确认的异常状态误报

正常退出后旧标签留下complete标记；同一浏览器另一标签重新登录，旧标签再遇Lab /me
503时，无视错误仍显示“已退出登录”，实际Coder /me200。已用真实新候选重现（只有503
是明确故障注入），不是正常退出配置又坏了。显示“无法确认当前状态”并允许重试，
401才可按匿名语义处理；完成标记不能覆盖未知/错误状态。只补该项，不重做正常十项。

## 证据

| 场景 | 私有忽略路径 | 结果 |
| --- | --- | --- |
| 旧输入/准入检查 | `target/review-round8/inputs-85b84c57/review.json` | 21/21 |
| 退出配置 | `target/review-round8/logout-config-w8VMx0/review.json` | 5/5 |
| 正常真实浏览器 | `target/review-round8f/browser-independent-EBYg3x/review.json` | 10/10 |
| 增加异常恢复反例 | `target/review-round8f/browser-independent-CiX1Nb/review.json` | 原10项仍过，新增1项失败 |
| 新交接/准入反例 | `target/review-round8f/readiness-c538f19a/review.json` | 3通过/8未满足 |
| 实际静态集成配置 | `target/review-round8f/identity-36e0a7a9/integration.json` | 原handoff不变、公开配置来源可追溯 |

8个未满足场景不是8个独立运行时漏洞，当前没有新平台对外部署。对应复现脚本在
`scripts/review/r8f-readiness-probes.py`、`r8f-identity-integration.py`及已适配的R8浏览器脚本。
下一步仅[联合收尾](../coordination/workers/ROUND8-JOINT.md)，统筹不代写产品，不新worker，
现场操作仍留用户与统筹。
