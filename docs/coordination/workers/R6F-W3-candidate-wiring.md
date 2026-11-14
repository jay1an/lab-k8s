# 给W3：让官方候选的配置、网络和回滚相互一致

你继续W3，基线 `coordination-round6-review-v1`。先读ROUND6-FIXES、COORDINATOR-R6与AGENTS；
原干净工作树新分支`worker/w3-round6-fixes`。范围Runtime、deploy/lab-runtime、可信模板、
coderaccess、deploy/coder-candidate，报告W3-R6F；不改其他owner目录、不新开worker。

官方二进制对当前wildcard已实际报错：hostname must not contain a scheme。
renderer接受sha256:xyz；新Coder标签和Runtime投影不匹配；回滚会级联删除Namespace。

请完成：

1. 应用wildcard统一为无scheme的`*.apps.coder-candidate.lab.internal`，与Policy/Portal相同；
   public origin规范值、Service3000、helper绝对路径和私有URL/令牌Secret键完整可消费。
   不再依赖未交代的Secret内容。用固定官方二进制实际解析/启动同一候选配置，不能只渲染YAML。
2. 沿用官方镜像+W1只读运行包PVC，在Coder namespace绑定；校验包manifest/源码ref/必需文件/
   执行位/terraformrc镜像路径等接口。W1目录仍由W1实现，不复制他人未审实现。
3. Coder Pod提供Runtime现有选择的`app=coder`兼容标签，投影Coder ServicePort为3000；
   与W2输出逐项核对。准入、用户namespace RoleBinding、全部工作负载gate标签链继续fail closed。
   用实际渲染后的labels/ports验证网络选择，不只检查文件存在。
4. renderer严格解析数据，不把输入作为任意shell脚本source执行；digest必须64hex且来源核验，
   拒绝全重复假digest、未知/占位输入、非法DNS/namespace/selector/CIDR、userinfo/路径/端口不一致。
   真实执行候选输入缺失就blocked；合成smoke与可部署状态分开，不能称fake digest“complete”。
   包括Runtime镜像/TLS/CA/secret引用等未决输入的清单，不能只检查Coder6对象就宣称平台就绪。
5. 删除`kubectl delete -f`含Namespace的回滚建议，给精确候选工作负载允许清单；保留Namespace、
   PVC/PV/Home/数据库/ledger/准入，不关闭gate/放开网络、不重启旧emptyDir。确认PVC跨namespace
   不可挂载，操作前置与保留清单一致。
6. 统筹普通用户已读到host systemd服务`lab-portal-gateway.service`，执行
   `/etc/lab-portal/caddy run --config /etc/lab-portal/caddy.json`，配置目录无读取权限。
   交现场联合验收需要核对的443监听、Caddy路由/TLS和新候选隔离入口步骤，不提权读取或修改。
   不假设ingress-nginx。把W4公共Policy目标改为`lab-policy-public:8099`、官方Coder3000；
   内部8100不入外部路由，WebSocket/应用子域/官方登录回跳保留。
7. 保留真实原生连接操作包，但报告逐项已实测/待现场。当前没有候选运行，不能把本机结构/静态
   页面验收当PTY/Jupyter kernel/VS Code/SSH通过。旧账号和模板不自动接管。

跑Go测试/vet、离线TF init/validate与5个mock plan、gate检查、renderer负例、官方进程输入验证，
报告`docs/reports/W3-R6F.md`并给准确待联合输入。所有root、集群写/server dry-run、DNS/TLS/
网关配置、镜像导入、真实工作区与DB恢复继续不执行，4190保持。
