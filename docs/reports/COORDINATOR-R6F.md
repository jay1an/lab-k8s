# R6F统筹验收：原404/wildcard已关闭，发布与5位密码闭环仍未通过

日期：2026-11-14。分支`integration/review-round6-fixes`，四方合成点`32d5925`。
后续报告/复现/任务统一定位`coordination-round6-joint-review-v1`，是**待修订标签，不是部署批准**。
统筹没有代写产品修复，也没有执行root、集群写/server dry-run、真实库恢复或现网切流。

## 已读取并合成

| Worker | 原始提交 | 集成提交 |
| --- | --- | --- |
| W1 | ae4428b、8b896f8 | 7864580、f1a066b |
| W2 | 24ace36 | b283a13 |
| W3 | 9fba63f | 82bd5b4 |
| W4 | 96bb599、91b1bcd | a253405、32d5925 |

读取四份W<n>-R6F及W2-AUTH5-EVALUATION，检查对应运行包、真实源码、渲染和交付产物。
原R5/R6已通过标签保留，main未改，现有4190和旧平台不替换。

## 已通过的实际复验

- 前端`npm run check`：45项通过、17项live默认跳过；契约、类型、生产构建及无fixture扫描通过。
- 实际Resources→Policy→LiveApi链路再执行9项v1.1、8项v1.2健康、8项v1.2部分故障，25次通过；
  最上游Kube/Coder仍为回环模拟，不等于现网资源或原生连接通过。
- Policy全量Go测试（独立PG16）及vet通过；Runtime Go测试/vet通过。
- 真实普通用户nginx复验`/healthz`、`/lab/`、`/lab/resources`、实际JS资源全部200。
  原R6门户六个检查全部通过；公开配置错配/占位打包已拒绝。
- 在干净合成点生成了正向静态包：`target/lab-portal-release/manifest.json`，source_ref
  `32d59258d298...`，5文件；未构建镜像、未部署。后续HEAD变化后须重建，不能改包内ref冒充新版本。
- 官方Coder原始二进制以**无scheme wildcard**成功解析并启动回环HTTP监听；测试用不可达合成PG
  并在4秒后结束进程，只证明参数解析，不证明候选数据库/集群可用。
- 新恢复工具能检测管理员、预算、template_id及reserved GPU变化；引号/中文seed与独立管理员初始化通过。
- `verify-candidate-db.py --self-test`通过，但下面的其他数据漂移/认证问题仍存在。

存储/可信模板本轮未修改，原37+55项和五个TF mock plan证据保留，没有为凑数量重复运行。

## 统筹自身验收程序的修正

上一版`r6-candidate-probes.py`是首轮故障复现，配置段把未完善示例同时用于正负例，Coder段又假设
合法启动会立即退出。这两点确实不适用于修订后的接口，**不计为worker错误**。
新增`scripts/review/r6f-candidate-probes.py`：正向使用独立合成、合法输入；正常监听的超时按预期
处理；所有数据库随机创建并finally清理；产品不改。旧脚本仅保留历史，门户六项仍可直接使用。

## 尚未通过的可复现发布检查

新版28项：10通过、18失败；失败项有共同根因，不是18个独立缺陷。
结果：`target/review-round6-fixes/probes-{config,pack-coder,portal}.json`和`all-probes.json`。

### W1：交付包与存储接缝

- 实际交付`/tmp/r6f-pack`校验失败：kubernetes provider zip无执行位。不要修复原包后改称交付时通过；
  应交新的不可变包。zip本身不应要求执行位，应验证解包后的ELF及真正Terraform init。
- 仍只有coder/kubernetes，没有external 2.3.4，可信模板无法完整离线初始化；`--require-providers`
  不可在正式候选中用于减掉缺失依赖。
- W1 PVC叫`runtime-pack`，W3默认挂`lab-platform-runtime`，两者直接组合会等待不存在的PVC。
- 仍只构建helper，没有按要求交Policy/Runtime/Resources普通用户二进制和共同ref来源清单。
- Coder `db-verify.py`未改，仍只比行数；JOINT-OPS补一句“需要比ID”不能替代实际检查器。
  candidate-artifacts README调用也未跟上新增必填参数。

### W2：渲染结果与运行环境仍不一致

- 配置unit实际 **18通过/2失败**，不是报告所说20通过。失败是旧wildcard/secret标记断言及仍要求
  合法嵌套hostname被拒；应更新产品自己的测试，不能沿用旧期望。
- `policy.env`有Coder port3000，但`deployment.patch.yaml`遗漏该项和其他监听/provisioner配置，
  应用到原清单后显式8080仍覆盖默认值。summary称deployable=true，patch却没有image，原REPLACE仍在。
- 校验接受显式`:443`，渲染却原样写AllowedOrigins，浏览器默认省略443后现有Policy字符串比较失败。
- 先成功渲染再删镜像digest并复用同一输出目录，summary=false但**旧部署patch仍留着**。
- 恢复工具仍漏掉resource_pools、desired_revision及其他控制表；逐项改变均漏检。它移除了
  registered_at等时间字段，Home注册时间变化也漏检。pg_dump/restore应保留存储时间值，不能为了
  两库分别seed产生不同时间而忽略它们；应由一个合成源库真正dump/恢复后比较。
- DSN解析仍丢掉密码和sslmode等查询参数。捕获其启动psql的参数/环境已证明未传递，生产Secret DSN
  使用认证/TLS时不能正常核验。
- 差异输出会包含整行audit JSON；插入纯合成canary后原文出现在结果中，不能声称凭据/内容已脱敏。

### W3：调度与严格输入

- 重新只读GET三节点taints：`lab-control-01`有`node-role.kubernetes.io/control-plane:NoSchedule`，
  两计算节点无taint。运行包local PV固定控制节点，而Coder无相应toleration，卷名即使修正仍不能调度。
  不需要修改节点taint，给候选自身准确toleration即可，由worker实现。
- renderer仍接受`API_SERVER_CIDR=999.0.0.179/32`，以及helper URL端口81000（子串误匹配8100）。
  应按IP/URL语义解析，不能把正则/子串当严格验证。
- 原wildcard、app=coder兼容标签、helper URL/Secret引用、精确回滚白名单等修改有效，保留。

### W4：发布布局通过，溯源与失败处理仍有缺口

- `write-build-metadata.mjs`在`web/lab-portal`目录运行git status，却传`web/lab-portal`相对路径，
  导致检查了不存在的嵌套目录。临时Git测试仓库明确有脏源文件，metadata.dirty仍false；恢复源文件
  后可把该次metadata打成“干净”发布包。这是独立测试夹具，不修改实际产品源码。
- `validate-candidate.mjs`把kustomize失败统统捕获为“kubectl不可用”，在其他字符串检查通过时
  仍退出0并写空清单。用只返回失败的本机假kubectl已复现；缺工具或渲染错误必须失败关闭。

## 5位密码评估：不接受直接写Coder密码表作为交付方案

用户要求新设/重置5位，尚未实现。W2报告主要复述旧哈希登录测试，OIDC只检查help选项存在，
未跑独立IdP、五位新设/重置、账号转换与Cookie闭环。没有新的只读token“有工作区/构建数据”验证。

报告推荐短期先用“官方API设置随机密码，再直接覆盖密码hash”方案，与补充任务明确禁止把该路径
作为日常建号/重置方案相冲突，统筹**不采纳、不部署**。合成哈希测试保留为兼容证据即可。
继续原W2，须交成熟独立IdP+官方OIDC实测或具体可重现失败；最小上游补丁只作成本对照，不实施。
不得再以“下一轮需要验证”替代已分配任务，更不能自动接管现有Keycloak。

## 已补齐给worker的具体依赖

此前external所谓缺失是盘点不完整：`/tmp/tf-mirror/.../external/2.3.4/linux_amd64/`一直有ELF，
文件SHA为`4f91f29f3e9e870418b8c9531d891dc25490d14d5e1f35ecd4e8518413931ad1`。
统筹又下载了官方压缩包，按[官方external校验表](https://releases.hashicorp.com/terraform-provider-external/2.3.4/terraform-provider-external_2.3.4_SHA256SUMS)
核验zip SHA `59f6a6f31acf66f4ea3667a555a70eba5d406c6e6d93c2c641b81d63261eeace`，zip内ELF与该缓存一致。

Terraform1.17.1官方zip按[官方校验表](https://releases.hashicorp.com/terraform/1.17.1/terraform_1.17.1_SHA256SUMS)
核验SHA `4638628058e71a55212b1c563712eac03b902128f40740f3dc8174df12135061`；内ELF SHA
`1eaecd79a92a0114d70017b5d5e274c12e5b4561d971ff0b5e24073cddd287dc`，与现有toolchain二进制一致。
只做产物核验，没有为worker代做发布包。

两个zip及验证记录在`target/review-round6-fixes/official-inputs/`，完整绝对路径见R6J-W1提示词。
原包/原资产不覆盖。

[Keycloak官方zip指南](https://www.keycloak.org/getting-started/getting-started-zip)当前明确列26.8.2与
OpenJDK25，可在用户目录解压做回环开发测试。没有系统Java不等于需要root安装；W2先盘点、固定并
校验用户态JDK/Keycloak资产。未下载/启动身份服务，本轮不冒充OIDC验证通过。

## 下一步

按`docs/coordination/workers/ROUND6-JOINT.md`和四份R6J提示词补齐具体接缝；继续原worker，不新增。
先修可独立复现的问题，再做共同版本核对，之后才进入现场联合验收。root、任何集群写、真实恢复、
网关/DNS/TLS、现有Keycloak及旧emptyDir不动，原生连接仍待真实候选运行后验收。
