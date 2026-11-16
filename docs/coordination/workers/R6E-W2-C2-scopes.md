# 原W2，C2：有效同目标请求下的只读凭据与写权限对照

本任务已交付，权限效果经原29/29、统筹独立15/15确认；当前只执行[C2收尾提示词](R6E-W2-C2-FIXES.md)，不重复派发下文完整矩阵。

继续`worker/w2-round6-auth-evidence`，当前`131e701`；保全工作树，不新worker/分支。
先读统筹`docs/reports/COORDINATOR-R6E-C1.md`最新验收：A/B/C1均已通过，不返工它们。
本次只补原E4剩余读写权限证据，不部署平台、不改上游Coder/冻结API或实现生产账号同步器。
统筹只指导/合成/验收，实现由你完成。

## 1. 一组身份与两个scope对照

自己的官方Coder/随机PG/最小Terraform模板，准备服务测试账号S（Coder owner角色）、
普通成员A/B，真实成功build及非空参数。仅需Coder/PG/Terraform，不要求启动Keycloak。
从同一个S签发：RO=`scopes=[workspace:read,template:read,user:read]`，ALL=`scopes=[all]`。
每个token先GET users/me确认有效、UUID为S；生命周期足够长，lifetime纳秒，例一小时3600000000000。
不要用不同角色账号代替同一S的scope对照，不静默将RO放宽为all，不用Premium服务账号接口。
S的owner只为合成本机正对照，不授给普通成员，不把Coder角色当Lab管理员，不签发生产凭据。

## 2. 先证明跨owner读取确有非空内容

S的RO读取A的workspace、实际build、build parameters，核对workspace ID/owner、build ID/
workspace关联、具体参数值，不能只看200或空列表。模板/用户必要读取一并列最小scope。
另给普通成员A相同scopes的RO，确认self/自己的workspace可读，默认未共享的B workspace
仍被拒；相同scopes不应额外授予跨owner角色权限。给实际ACL/角色前提与状态，不伪造结果。

## 3. 逐项使用相同有效请求和相同目标

每行先准备合法前置状态，用ALL读取确认对象存在，再拍受保护状态快照；RO发请求后验证拒绝
且未改状态/未增加build或参数，再由**同一S的ALL，对相同目标、相同完整body**执行并验证效果。
不复用坏请求400、过期401、错误路由/不存在对象404、状态冲突409作为权限拒绝证据。
隐藏存在性的403/404可接受，但必须有同目标ALL正例。不同对象/不同name的成功不能冒充该行正例。

| 写操作 | 有效请求与准备要点 |
| --- | --- |
| 创建workspace | 真实template/version、合法唯一name、非空参数；RO后仍未创建，ALL同名同body创建并build成功 |
| 启动workspace | 先由ALL停止并等job成功，确认stopped；RO后无新build，ALL同transition=start成功 |
| 停止workspace | 先确认running；RO拒绝，ALL同transition=stop成功并等job完成 |
| 改规格/参数 | 先停并确认释放，向同一workspace POST build start+rich_parameter_values修改cpu；ALL成功后GET实际新build参数确认改变，不用无效PATCH cpu字段 |
| 删除workspace | 真实现存对象且无进行中job；ALL相同delete build成功后验证删除状态 |
| workspace改名 | 先在本机模板开启allow_workspace_renames；RO拒绝且名字不变，ALL同一PATCH body返回204且名字确实改变 |
| 修改用户资料 | 对S自身PUT users/<S>/profile，username必填，name可作变化字段；RO不改，ALL同body200并核对效果 |
| 修改模板资料 | PATCH templates/<id>的description等有效字段；RO不改，ALL同body200并核对效果 |
| 创建模板 | 为此行准备**尚未关联模板**的成功templateversion；RO后未创建，ALL同name/version请求201，避免复用已绑定版本导致假400 |
| 创建用户 | 合法内部标识/username与官方有效nativeAPI字段，仅为权限fixture；RO后无新行，ALL同body201，不替代既有IdP五位密码运营方案 |

共享相同数据可行，但前一行ALL操作可能改变状态；每行明确恢复或准备正确状态，不用409凑拒绝。
所有异步ALL操作轮询真实job终态，遇failed/canceled就报告失败，不把201/202当已完成。
快照比较受保护字段及相关行数/ID（workspace/build/参数/资料/模板等）；正常审计/last_seen等
访问记录不属于业务变更，不因它们变化误报。不要在scope测试中直接SQL写出期望结果。

## 4. 固定官方版本的改名500单独分类

已实证：RO改名会HTTP500并带明确rbac: forbidden，ALL同对象204；这是官方错误码兼容差异。
仅当**status=500、结构化detail确为授权拒绝、业务字段未变、同目标ALL成功**同时成立，
可认定权限确实阻止写入，并单列HTTP缺陷。不能把任意500或正文任意出现forbidden都当通过。
不改上游/冻结接口以凑403，也不把功能开关未启的400当授权拒绝。

## 5. 输入与API依据，均已就绪

可复用auth5_workspace.py的模板/资源流程与C1共享helper，新增请求使用B checked client。
若用原native启动代码，保留A的私有config/cache、0700/0600、成功后登记和清理失败非零，
别把plain base.OPENER绕行带回来。允许一个本机内置Terraform provisioner，不连接Kubernetes。
固定官方源码`target/review-round1/coder/codersdk/`：workspaces.go、workspacebuilds.go、users.go、templates.go、
organizations.go、apikey.go给出实际路径字段；修改资料是PUT `/api/v2/users/<id>/profile`。
job查询为GET organizations/<org>/provisionerjobs/<id>，不是全局/provisionerjobs。
API token用Coder-Session-Token header，禁止放URL/日志/报告。
固定Coder v2.38.7、Terraform1.17.1、coder provider2.20.0已就绪；工具在
`/home/jay1an/coder/toolchain/bin`，镜像`/tmp/tf-mirror`或`/home/jay1an/coder/toolchain/provider-mirror`，
用自己的TF_CLI_CONFIG_FILE filesystem_mirror，不下载新依赖。测试PG16为127.0.0.1:55432、
用户labpolicy，仅自己的随机库。模板只coder_parameter/terraform_data，无Agent/hostPath/local-exec。

## 6. 交付

交源码/有效测试、`docs/reports/W2-R6E-C2.md`、更新AUTH5-EVALUATION当前结论。
矩阵逐行写RO状态、未变证据、ALL状态/实际效果、前置状态、精确scope/角色/目标ID；
raw token/密码不入结果。给准确source_ref、完整重跑命令、通过/失败和未执行项。
若某路由/字段失败，读真实error和固定SDK，不删掉失败行来声称全部完成。
只跑本次新C2和受影响共享helper的必要回归，不重复A/B/C1全套或Go/Portal检查。
root、集群写/server dry-run、真实库/账号/已有Keycloak、NFS/配额、宿主socket、网关/DNS/TLS、
镜像导入/部署切流不做；4190与旧平台保留。C2完成也不代表现网或真实NAS/PTY/IDE已验收。
