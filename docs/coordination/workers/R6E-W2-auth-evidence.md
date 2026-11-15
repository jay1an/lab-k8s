# 给原W2：修正无效对照，执行剩余鉴权验收

当前按[R6E-A](R6E-W2-A-session-cleanup.md)先验E6+E1；本文仍是整体E1–E6验收要求，
未做项保持待办，不要求在A批扩展到全部范围。

从`coordination-round6-auth-evidence-v1`建`worker/w2-round6-auth-evidence`。
先读ROUND6-AUTH-EVIDENCE、COORDINATOR-R6D和原R6D任务；范围与现场边界沿用。
只需原W2继续，不新增worker；统筹不代写你的实现。当前转换流程已接受，保留它。

## E1：同一个账号的撤销矩阵，不能交叉使用会话

你目前reset Alice，随后用`fresh_opener`读的是Erin。统筹已实际确认，不能据此说
“重置不影响Alice会话”。不要用含糊的opener变量；每个用户、每份Cookie/API key显式命名。

每行动作使用新准备的目标账号A及仍有效的Cookie/API token；先用两者`/users/me`确认均为
A的不可变UUID，并用另一账号B作对照。动作后仍检查同一个A，而不是B或已退出的Cookie。
逐行实测：IdP密码重置、IdP停用、IdP用户会话注销、Coder logout、Coder suspend、
显式删除一个API key。记录Cookie/token前后状态、账号UUID一致性、B是否受影响，
需要恢复/重建目标会话时写明步骤，不让前一行操作污染后一行。

不预设IdP操作会自动撤销Coder，也不预设logout只撤一个还是全部。必须实际观测，
列出候选接线需调用哪些官方API、何时判定撤销完成，失败时怎样报告。
token取正确生命周期，避免短到几纳秒导致过期假阴性：`lifetime`是Go duration纳秒，
参考已有`r6-official-token-probe.py`。官方header为`Coder-Session-Token`；不将token写报告。

已有固定源码`target/review-round1/coder/codersdk/apikey.go`提供真实流程：
CreateToken→APIKeyByName（GET users/<id>/keys/tokens/<token_name>）→DeleteAPIKey
（DELETE users/<id>/keys/<key_id>）。不要再写“缺真实key id流程”而不试。
Coder suspend/activate路径看同版本`codersdk/users.go:UpdateUserStatus`。

## E2：候选必须拒绝允许域内未知身份

当前ALLOW_SIGNUPS=true，统筹额外新建`qa-unbound@users.coder.invalid`，未预建Coder账号，
真实登录后自动建号200。Mallory域外403不能证明未知subject被拒。

把“演示自动建号”与“正式候选拒绝未知身份”明确分阶段测试。候选阶段设置false并重启同一
随机Coder库：已绑定Bob/Erin仍能全新OIDC登录，允许域内、verified email的未知身份被拒，
数据库确认没有创建新Coder用户；未知域负例保留。演示开关不能写成候选默认。
绑定使用管理员控制的保留域email、稳定sub；不允许用户修改claim来认领已有账号。
不把owner/IdP角色自动映射为Lab管理员。

## E3：实际登录完成后的回跳，标准Cookie处理与日志

你用已经disable的Alice做外部redirect；统筹实测`/users/me`401，停留127.0.0.1不代表
成功登录后的回跳安全。改用enabled、密码正确、已绑定账号，全新会话，断言认证成功及同UUID。
验证正常受控`/lab/`回跳，及外部/协议相对URL被拒或归一到受控本地路径。
拦截/记录不允许的跳转即可，不实际向外部站点发送Cookie/密码或发请求。

`browser_login`现在仍手拼全部Cookie到form action且无目的地约束。使用标准CookieJar，
对初始URL、form action、每次redirect执行已知Coder/IdP origin约束。若HTTP localhost
Cookie标志需要实验专用适配，解释原因并严格限制在本次回环；不绕过state/nonce/issuer/
email_verified，不能声称实际浏览器或生产TLS已验收。0600日志也要隐藏code/state/token/
Cookie/私钥；删除post-login完整URL/正文调试输出，报告只写判定。

## E4：非空workspace/build/parameters，已授权且工具已提供

本轮必须实际执行，不能继续写“缺合成模板/provisioner”。允许你创建自己loopback Coder
的最小合成模板、版本、非空workspace/build/富参数；不需现网模板、Kubernetes或GPU。
可用内置Terraform provisioner（自己的Coder从`--provisioner-daemons 0`调成1），
PATH只给该子进程加`/home/jay1an/coder/toolchain/bin`，不改系统配置。
现成Terraform1.17.1；coder provider2.20.0在`/home/jay1an/coder/toolchain/provider-mirror`
和`/tmp/tf-mirror`，external2.3.4也已提供。为自己进程创建独立TF_CLI_CONFIG_FILE，按镜像
现有格式用filesystem_mirror离线安装；不重下大包，不改共享镜像，验证错误给具体日志。

可选最小模板只用`coder_parameter`加`terraform_data`，无Agent、无外部资源。
禁止Kubernetes、hostPath、local-exec、宿主socket或真实计算资源。应保留非空参数值以便
精确验证GET结果，不能用空列表或不存在UUID代替正例。

固定源码的输入与API链（逐步轮询实际job结果，不能只看202/201）：

1. `codersdk/files.go`：POST `/api/v2/files`，Content-Type application/x-tar，返回hash是file UUID。
2. `codersdk/organizations.go`：POST organizations/<org>/templateversions，storage_method=file、
   file_id=<hash>、provisioner=terraform；等待job成功；再POST organizations/<org>/templates，
   name与template_version_id。CreateTemplateVersionRequest/CreateTemplateRequest是实际字段。
3. POST users/<owner>/workspaces，template_id、name、rich_parameter_values；
   等build成功，GET实际workspace、build、workspacebuilds/<id>/parameters验证ID/参数/owner。
4. 转换前后比较同一个有数据workspace的owner、ID、build/参数、Policy Home/binding；
   不把只有静态Home行的转换扩大为有工作区迁移已通过。

生成受限`scopes=[workspace:read,template:read,user:read]`和all正对照，验证跨owner所需
读取实际得到目标对象；如需额外最小scope，给精确官方scope及理由，不默默改为all。
受限token创建/启动/停止/改规格/删除workspace、改用户/模板等写必须被权限拒绝，
不能把坏请求400、已过期401、对象不存在404当授权拒绝。all对照对**相同有效请求与相同权限
目标**应可写；官方隐藏存在性返回404时，用all成功证明该对象确实存在，再核对数据库未变。
保持已有租户/成员角色权限；专用owner读token方案并不代表要给普通用户owner。

## E5：空email迁移证明明确边界

新schema拒绝空值只证明约束存在。不能说这就测试了旧空email到保留域映射。
在自己的随机库里，允许构造明确标注的旧schema兼容fixture（暂移除该约束仅用于合成旧行），
在官方Coder启动前演练一次性email元数据映射并恢复官方约束；不改上游源码或真实数据库。
验证非空workspace owner、UUID、旧密码兼容及Home/binding；给映射唯一性/大小写冲突、
快照、权限、失败回滚步骤。不要求本轮开发现网批量工具；不能直接写密码表作运营方案。

## E6：启动失败清理与完整交付

统筹`python3 scripts/review/r6d-auth-review.py --startup-only`已复现：Popen后wait异常，
main尚未拿到进程，finally会漏掉它。进程一启动就登记，启动异常/超时/Ctrl-C均终止并wait。
只跟踪自己成功创建的数据库和进程；DROP失败不能静默宣称清理成功，给有界错误摘要。
保留正常三库清理；唯一输出目录不能盲删已有kc，原始环境/数据不入Git。

交`docs/reports/W2-R6E.md`，逐条E1–E6写实际命令、精确source_ref、通过/失败及证据路径；
W2-AUTH5-EVALUATION顶部只保留一致当前结论，旧缺工具/转换未证明等内容标为历史。
程序退出0必须对应本轮全部必测用例已执行且通过，不拿29项全绿替代未执行项目。
若确有阻塞，给实际失败命令和错误后继续其他项，不重复“需要下一轮提供模板”。
不执行root、集群写/server dry-run、真实恢复/迁移、已有Keycloak、网关/DNS/TLS/切流；
4190保留。当前只补独立证明和候选接线输入，不提前部署或签发生产全权限凭据。
