# 原W2：C2权限功能已通过，只补实验收尾

本批两类阻塞已通过8599f2a修订与统筹实际故障注入验收。只剩v2测试模板格式小项，已并入[R7-W2](R7-W2-identity-backends.md)；下文为历史，不重跑已过矩阵。

继续`worker/w2-round6-auth-evidence`，当前`71adca5`；保留已有提交/工作树，不新worker/分支。
先读统筹`docs/reports/COORDINATOR-R6E-C2.md`。原29/29、独立15/15，10种RO/ALL同目标
写入效果已证实；W1/W3/W4、A/B/C1和权限矩阵设计不返工，统筹不代修源码。

## 1. 复用已验收的清理语义，修新入口

`auth5_scopes.py`当前在CREATE之后、try之前准备tf目录/配置，且finally只打印DROP失败。
应让清理保护覆盖首次成功分配资源后的全部步骤：先初始化本次归属记录，CREATE成功后
立即登记，不能CREATE失败也登记；初始化/启动异常、中断和正常结束都进入本次资源清理。
复用A/C1已验收的清理返回模式，实际消费`cleanup_databases`失败，成功业务+清理失败必须
非零，原业务异常优先保留。进程沿用terminate→wait→必要时kill→最终wait；私有config/cache、
0700目录/0600日志与结果不退回。只清自己成功创建的库，不按前缀扫库，不吞异常报成功。

补小范围有效回归，至少：

- 正常业务return 0，但注入DROP失败，实际main非零，脱敏报告失败；不能只测helper返回列表。
- CREATE成功后、tf目录/配置准备失败，确实进入清理且库无残留，原异常保留。
- CREATE失败不登记、不误删；原业务异常同时遇清理失败时仍保留原异常。

可按C1拆run/main，但不规定实现；不修改上游Coder/生产接线或已有服务。

## 2. 解析结构化500授权错误，补假阳性反例

改名、profile、template metadata三处不要再对整段body做`"rbac: forbidden" in body`。
解析JSON并检查detail；固定v2.38.7实际的两种授权detail为：

- 改名/profile：`unauthorized: rbac: forbidden`
- 模板：`execute transaction: update template metadata: unauthorized: rbac: forbidden`

允许固定版本的真实包装，但不能任意正文包含就接受。还需数据未变及同目标/同body ALL
确实成功；不能只靠helper判授权。格式不对/未知500保持失败，不改成403或改上游。

负例至少含：只有message提及`rbac: forbidden`而detail为数据库故障；detail缺失；
非JSON/无关500；未知detail中随意夹该短语。两个真实授权detail为正例。
反例应让调用方对应case失败，不用“故意失败的测试自身退出0”混成矩阵功能通过。

## 3. 补齐现有证据并校正文档

启动/停止/改参数/删除现只断言RO状态；补入其业务字段/build ID/相关行数与参数在RO前后
不变的断言或快照，ALL后仍核对实际job/效果。这是原矩阵已有要求，不新增操作范围。
改参数前确认停止job succeeded及当前stopped，不能忽略前置job失败。
报告中的改规格前cpu=4改成实际S的cpu=2；A的跨owner读取仍为4。记录实际身份/目标ID、
前置状态、scope与准确数量，不输出token/密码。将新增内嵌v2模板格式化，使fmt -check通过。

## 4. 交付和验证

更新源码、针对性测试、`docs/reports/W2-R6E-C2.md`和W2-AUTH5-EVALUATION当前结论。
本次只跑修改后的C2正常链一遍、新增清理/分类反例和新增fixture的fmt检查；共享A/helper
未改不用重跑既有19/7或A/B/C1、Go/Portal。给准确source_ref、命令、通过/失败和未执行。

统筹观察器在集成分支`scripts/review/r6ec2-scopes-review.py`。正常模式已15/15，
支持`--inject-drop-failure`、`--inject-setup-failure`及`--inject-misleading-500`诊断；
最后一种是故意替换真实500响应的负例，原版仍29/29，不能把它当正常授权成功。
验收清理失败非零时单独注入DROP，不让另一项失败产生的非零掩盖DROP吞错。
无需复制统筹脚本到你的分支，也不要依赖它替main清理或修改你的请求。

root/集群写/server dry-run、真实库/账号/已有Keycloak、NFS/配额、宿主socket、网关/DNS/TLS、
镜像导入/部署切流均不做，4190与旧平台保留。完成本批也不是生产迁移或真实终端验收。
