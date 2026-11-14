# R6C统筹验收：W1通过，只留W2完成鉴权证明

2026-11-15（新加坡）。分支`integration/review-round6-closeout`，源码合成点`7548854`。
后续定位`coordination-round6-auth-review-v1`是待鉴权收尾基线，不是正式部署批准。

## 导入方式

| Worker | 原始提交 | 集成 |
| --- | --- | --- |
| W1 | 81a5898、3250015 | 2338740、988e3b2，完整导入 |
| W2 | 109c866 | 7548854，仅导入两份报告、Policy清单、auth5实验源码 |

W2分支还误跟踪`services/target/`下507个生成文件，共192,814,962字节，包括Keycloak JAR、
H2数据库和日志。其“生成数据未入Git”说法与实际提交不符。集成分支没有导入这些文件，新增精确
ignore规则阻止该路径再次误入库；原worker分支保留本地取证，不改写历史、不发布该原始提交。
当前实验脚本ROOT本身已正确，生成目录可能来自早期尝试；不能把历史目录误判成当前ROOT仍错误。

## W1本机验收通过

- `r6j-database-probes.py`对固定官方Coder实际schema、随机PG库及真实dump/restore的5项全过：
  缺表拒绝、相同数据通过、密码hash变化、文件data变化和status变化全部正确处理。
- counts-only路径明确非验收，要求指纹步骤；不再把相同行数当恢复成功。
- 新包`/home/jay1an/coder/target-r6c/pack`校验通过，包含3 provider、官方Coder、Terraform/helper；
  source_ref `b5912e4`，本轮没有Go运行时代码变更，组件来源可核对。镜像未构建。
- W3静态scheduling组合检查通过：PV/PVC.volumeName/claimRef/Pod引用一致，控制节点toleration匹配。

本机通过不等于真实PG18.6备份恢复、NFS硬配额、PVC绑定或工作区重建通过，这些仍待联合验收。
W1本轮结束，无需再返工。

## 部署与既有检查通过

- 原28项以新包重跑全过。
- `r6j-policy-environment.py`两项全过：合成base+patch后已没有未声明旧Secret envFrom，
  使用合成Secret值启动实际Policy，desired-state返回coder.service_port=3000及正确provisioner。
- W3/W4已通过项保持，本轮没有Go/前端实现变更，没有无理由重跑全部测试。

## AUTH5：提交版17/18；基础五位能力已真实证明

统筹用`scripts/review/r6c-auth-review.py`在自己的独立输出目录重跑提交源码；
真实Keycloak26.8.2/JDK25/官方Coder v2.38.7，全部回环端口和随机测试库。
结果17过、1失败，复现worker报告：

- 5位纯数字建号/登录、4位拒绝、管理员重置为5位混合密码、新密码可用/旧密码失效均通过。
- 新账号OIDC授权码流程、官方Cookie与CSRF验证通过。
- IdP停用后既有Coder会话仍200，说明不能假设身份服务操作自动注销Coder会话。
- 旧账号原始实验没有切成OIDC；已有旧Cookie导致其UUID/Home检查仍通过，这不能作为迁移成功证据。

该实验是HTTP客户端模拟浏览器协议（CookieJar/表单），不是实际浏览器/生产TLS/网关验收。
其手动Cookie头、自动建号开关、redirect=/workspaces、资料变更等还不能直接成为正式候选配置。

## 转换失败已定位：参数名与旧会话断言

固定参考前端`site/src/pages/UserSettingsPage/SecurityPage/SingleSignOnSection.tsx`使用
`oidc_merge_state`，worker构造的是普通`state`；后者不是发起账号转换的参数。

统筹用同一提交源码做独立诊断，**没有编辑产品/worker源文件**：只在测试进程将发出的参数名改为
官方形式，并另查真实Coder数据库、创建一份全新CookieJar重新经过真实IdP登录。

诊断`auth5-diagnostic-8657aea2/review.json`记录：

| 观察 | 实测 |
| --- | --- |
| 转换后数据库users.login_type | oidc |
| 丢弃旧会话后的全新OIDC登录 | 200 |
| 新会话账号UUID与转换前比较 | 相同 |
| 原脚本立即使用旧会话的两个断言 | 失败（旧会话已失效，不能再当作后置条件） |
| 合成Home的UID/GID/project/volume | 保持不变 |

诊断总数18过/2失败，是**保留了原错误断言**又增加两个独立正例的结果，不是worker提交已全过。
第一次仅改参数的诊断没有建立新会话，16/18，同样保留为定位过程。不能把这些数字混合成通过率。
最终应由W2把正确参数/真实后置条件/新登录写回可重复实验并提交。

结论：无fork的5位密码+标准OIDC转换路线已获得关键实证，尚未完成全部迁移与产品接线。
当前证据是保留域email账号的Coder UUID及静态Home行；没有非空工作区/build/grant运行链，不能
扩大成所有历史账号/工作区/卷均已迁移通过。

## 剩余只给W2

1. 正确转换参数、数据库login_type+全新会话证明；清理旧会话假阳性，回跳至Lab Portal评审路径。
2. 旧空email/改名/内部保留标识的实际迁移证明，保持不可变ID，不重建同名账号。
3. 非空workspace/build/parameters scoped token正负用例；允许自己的无Kubernetes资源合成模板。
4. IdP重置/停用/注销及Coder会话/API key撤销矩阵，列需显式调用的官方API，不假设自动撤销。
5. 清理实验生成文件提交及生命周期；原脚本finally漏清自己创建的Policy数据库，启动失败也可能
   留子进程。统筹包装器已捕获本次实际创建的2个库并finally清理、清理本次复制的Keycloak，
   不删除其他worker的旧库/目录。正式可复现实验应自己完成这些清理。

新指令`docs/coordination/workers/R6D-W2-auth-completion.md`；W1/W3/W4无需新任务、不新增worker。
全套报告与诊断位于忽略的`target/review-round6-closeout/`；原始HTTP调试日志权限0600，不提交。

本轮没有执行root、集群写/server dry-run、真实数据恢复、现网Keycloak、网关/DNS/TLS或切流。
现网/旧emptyDir/Home/PVC与4190保持，认证方案尚未正式接入。
