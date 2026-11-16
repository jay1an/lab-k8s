# 原W4：统一OIDC登录入口、退出登录与失效恢复

用户已明确日常只用OIDC，并指出门户没有退出登录。本任务是本轮新增的必要界面补齐；
此前“Coder暂保持现状”仅暂缓门户接管工作区功能，不取消统一登录和退出的要求。
沿用原`worker/w4-round6-joint`与原工作树，不新worker/分支，不改上游Coder源码。
先读中央`/home/jay1an/coder/development/docs/coordination/workers/ROUND8-CLUSTER-PILOT.md`、
`docs/coordination/PORTAL-REVIEW-R7.md`及原R7验收记录。已过身份/代理边界不返工。

## 范围与依赖

负责`web/lab-portal/`、自己原有的`deploy/lab-portal-candidate/`发布/本机代理部分，
交`docs/reports/W4-R8.md`。W2负责官方认证配置、IdP client的退出回跳及非敏感公开输入；
W3负责最终集群网关/清单，W1在共同ref冻结后打包。不要直接改W2/W3文件或冻结API。
可先并行实现界面/受影响检查；真实登录与退出等同一修订W2后端和活handoff，不用旧run冒充。
需要公开配置时只传经校验的issuer、client_id、固定退出回跳，不传client secret或任何token。

## 用户看到的行为

1. 匿名入口只有中文“实验室账号登录”，直接发起官方Coder OIDC流程，安全返回原Lab
   深链接。可以使用固定版本官方`/api/v2/users/oidc/callback?redirect=...`发起登录；
   必须实测，不再依赖先看到Email/GitHub/OpenID Connect选择页或按英文按钮文字点击。
   门户不收密码、不签会话、不自行解析/交换OIDC code/state；身份页保持中文与五位密码。
2. 已登录时在账号区域提供清楚可见的“退出登录”，成员和管理员都有，窄屏可用。
   执行期间防重复点击；退出后显示中文“已退出登录”和主动重新登录入口，不自动再次SSO。
3. 完整退出先调用官方`POST /api/v2/users/logout`撤销当前Coder浏览器会话，再由浏览器
   走本次Keycloak官方OIDC end-session流程，结束本浏览器身份服务登录。配合W2精确登记
   post-logout回跳；允许身份服务提供中文退出确认，不以隐藏确认/绕过校验凑一步完成。
   优先使用非敏感`client_id`与固定回跳，不为此把ID/access/refresh token读进门户JS。
4. 清除门户当前身份、CSRF和账户业务缓存，阻止旧请求晚到后回填；同浏览器其他门户
   标签页退出后失效，刷新/后退不能恢复可操作的旧身份。其他隔离浏览器中的另一用户
   保持登录。退出不停止/删除工作区，不使用suspend、管理员全用户logout或批量删key。
   官方logout还会清理该用户的应用连接key，按官方实际语义记录；不能宣称撤销全部API token。
5. 断网、Coder拒绝/5xx、IdP不可达或用户取消退出确认时，屏蔽本地旧敏感视图并说明
   哪一步未完成、给重试入口，不能只跳匿名页就显示“完整退出成功”。已失效401可以
   按实测当作当前Coder会话已失效继续IdP退出；超时/未知失败不能当作成功。
6. 为登录过期/state Cookie缺失提供中文恢复入口，重新从全新官方登录请求开始。
   不复用用户之前的回调URL，不记录code/state，不跳过state/nonce/CSRF。
   若需在代理层将已核实的特定回调错误变成中文页，保留失败状态，精确限定路径/错误，
   不泛化拦截或改写任意Coder响应；正式网关所需改动交W3。历史单次问题根因仍未确认。

## 配置和边界

- 仅允许本次已校验IdP/client和固定本地退出页；未知来源、空/非空userinfo、协议相对、
  外部回跳一律拒绝。对公开配置/新handoff字段提供版本与严格校验，不放宽原代理目标边界。
- logout遵循官方Cookie/CSRF/Origin规则，不用只清localStorage或删可见Cookie替代服务端
  注销。不得给浏览器管理员token或IdP管理接口权限，不新增通用代登/代理/重定向接口。
- Coder控制台与现有工作区链接保留；不增加门户创建Pod/终端嵌入等范围，不变更v1.1/v1.2。
- fixture/review/identity/live模式明确区分；真实模式缺配置时给明确错误，不回退模拟退出。

## 验收与交付

只跑受影响类型/构建、登录链接/退出状态/路由边界检查；更新真实浏览器验收程序：

1. 新隔离浏览器从Lab点一次登录直接到本次中文IdP，五位密码后Coder/Lab为同一UUID；
   成员/管理员各一次；直接Coder登录页的Email/GitHub配置效果由W2共同确认。
2. 点门户退出并完成IdP确认后，Coder `/users/me` 与Lab `/me`均401；刷新/后退不能操作，
   再主动点登录确实出现密码输入页，不凭旧SSO自动进入；重新登录仍同UUID。
3. 同浏览器第二门户标签页失效，独立浏览器另一用户仍200；API token范围按官方语义报告。
4. Coder/IdP分别失败、重复点击及失效恢复有真实或明确标注的针对性故障证据，不能把
   mock当完整退出；外部退出回跳被拒，内部路由仍不可达，原handoff过期/退役规则保持。

报告写前后端source_ref、活candidate_id/有效期、实际浏览器证据与截图私有路径、通过/
失败/未执行；本机新run供联合看页面，保留用户正在看的R7候选。旧4190等历史预览已由
统筹按用户确认退役，见中央退役记录；不重启旧预览或覆盖其保留数据。
不重跑无关R6/R7矩阵。root、集群写/server dry-run、现有Keycloak/账号库、TLS/DNS/网关
现场更改仍留联合验收；当前只实现/验证本机候选和准备正式接线。

## 已核对依据

固定v2.38.7源码`coderd/userauth.go:689`的logout撤销当前会话并清理应用连接key，
没有自动调用Keycloak退出；门户当前`src/components/AppShell.tsx`没有退出按钮。
官方[OIDC配置](https://coder.com/docs/admin/users/oidc-auth)与
[Keycloak退出说明](https://www.keycloak.org/docs/latest/server_admin/index.html)
可供参考，具体行为以固定二进制/Keycloak26.8.2实测为准，不升级依赖。
