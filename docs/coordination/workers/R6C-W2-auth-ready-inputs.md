# 给W2：工具已就绪，完成实际AUTH5；只补一个部署遗留入口

基线`coordination-round6-closeout-v1`，先读ROUND6-CLOSEOUT、COORDINATOR-R6J与原AUTH5完整任务。
原干净工作树新分支`worker/w2-round6-auth`，范围仍Policy（排除coderaccess）/candidate-config/报告，
不改上游、冻结契约或其他owner产品，不新开worker。配置20/20、恢复、角色token及原28项已通过，保留。

统筹已补做实际渲染env启动Policy，desired-state确认3000，这项不必再实现。但真实base+patch仍
保留未声明`envFrom: secretRef: lab-policy`（optional=false）。原聚合Secret不在新输入清单，
会造成容器配置错误或继续注入旧combined凭据。清理该遗留入口或给明确安全兼容设计，并对最终
合成清单核对。不要在测试里造一个旧Secret掩盖问题。复现`r6j-policy-environment.py`。

## 可直接执行的已验证本地工具

公共缓存根目录：
`/home/jay1an/coder/development/target/review-round6-joint/auth5-inputs/`

- Java home：`unpacked/jdk-25.0.5.0.2+1`，完整绝对路径加前述根目录；
  `bin/java --version`已退出0，Microsoft OpenJDK25.0.5.0.2。
- Keycloak：`unpacked/keycloak-26.8.2`；使用上述Java执行`bin/kc.sh --version`已退出0。
- 根目录有`verified.json`、`tools-ready.json`、两份原始archive。Keycloak zip SHA与上游发布
  API一致，Microsoft JDK tar.gz SHA与官方校验表一致；报告列完整SHA。

不必重新外网下载或申请安装Java。JDK只读复用，Keycloak**复制到自己的忽略target目录**再启动，
不要污染共享缓存。JAVA_HOME仅对子进程设置，不改系统配置或全局PATH。`start-dev`显式绑定
127.0.0.1及空闲高位端口，自己新建realm/client/合成账号，不使用已有SSO/Keycloak/凭据。

## 这次必须推进到实际断言

原`R6F-W2-five-character-auth-evaluation.md`仍是最低要求，本轮已排除“无成品/下载慢”障碍：

1. 真正成熟IdP设置最短5位，覆盖`12345`、5位混合字符、新建/管理员重置、4位拒绝、
   重置后旧密码登录失败；免真实邮箱，用管理员固定保留域标识，用户名仍是用户看到的登录名。
2. 固定官方Coder v2.38.7、独立随机PG及真实OIDC回调/Cookie/CSRF/Portal回跳，无Premium许可
   场景实际运行；help不算证明。回环开发HTTP只能作兼容证据，不宣称生产TLS/入口已通过。
3. 合成旧5位账号通过受支持convert-login绑定，前后Coder UUID/workspace owner/Lab subject/
   Home UID/GID/binding保持。补旧空邮箱情形的迁移设计与测试，不只创建原本有合法email的新账号。
   不假设sub==CoderUUID，不直接写密码表作为运营改密；若旧hash不能受支持迁移，明确首次绑定
   操作及影响，不虚构无感迁移。真实库/账号不读取写入。
4. 真正验证IdP停用/密码重置/session注销与已有Coder会话/API token的关系，不假设自动全部撤销。
   用户角色不自动映射为Lab管理员；日志/输出/token/私钥全部脱敏且不入Git。
5. 非空workspace/build/parameters scoped token测试**可以自行创建合成模板/版本**，不需集群模板。
   最小可信Terraform仅用terraform_data/coder元数据等虚拟资源，不含Kubernetes、hostPath、
   local-exec或真实计算资源。使用现有离线TF/mirror和必要本机provisioner，不连接真实Kube。
   实际读取另一个合成owner的workspace/build/参数；验证受限token禁止创建/启动/删除/改模板等写。
   Pending元数据即可证明API读取，不必GPU/Pod运行；不能把空列表200或自造HTTP JSON当正例。
6. 交完整可重跑实验脚本及断言，放自己模块内独立scripts/experiment目录，生产启动链不接实验。
   若失败，给具体版本/命令/响应及已尝试修复，继续其他独立场景；不要再只报告“下一轮需验证”。

完成`docs/reports/W2-R6C.md`及更新`W2-AUTH5-EVALUATION.md`，列精确源码ref/工具/模拟边界、
实际通过/失败/未执行项。方案在统筹验收前仍是评估，不自行接现网身份或改密码制度。
root、集群写含server dry-run、真实Secret/hash/备份读取写入、现有Keycloak、网关DNS/TLS/
宿主socket/镜像导入均不执行；4190及旧平台保留。无需新开worker。
