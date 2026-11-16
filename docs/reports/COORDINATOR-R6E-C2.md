# C2验收：全部关闭，R7候选另行验收

## 最新：最后格式小项已关闭

2026-11-16。102defd已导入d68a400；实际调用create_version到上传前截停，确实执行formatter及check；两份真实生成fixture的fmt-check均0，证据`target/review-round7/fmt-vjp2ufmu/review.json`。C2所有既定项关闭，保留之前31项及故障实证，不重跑全部32项。R7新身份接线单独见`COORDINATOR-R7.md`，其问题不反向否定C2结论。

## 前次：8599f2a核心验收通过，用户已选定隔离候选路线

2026-11-16。原W2修订`8599f2a`已导入`00082a2`。两类阻塞已修复，
权限/清理/结构化500分类的核心验收通过；用户已明确选择独立身份服务+官方Coder OIDC，
开始准备隔离候选。未批准现场部署或接管已有Keycloak。

本次实际执行：

| 模式 | 实际结果 | 证据目录（target/review-round6-auth-finish/） |
| --- | --- | --- |
| 正常C2 | 原31/31，独立15/15，worker退出0，自行清理 | c2-fd32925a |
| 真实入口DROP失败注入 | 原31/31，worker退出1，独立15/15 | c2-36b1196f |
| 实际三处RO响应替换为无关500 | 原28通过/3拒绝case失败，worker退出1，独立16/16 | c2-cc5907ea |
| CREATE成功后真实tf目录创建异常 | 原OSError保留，本次库自动清理，独立2/2 | c2-d267798f |
| worker针对性清理/分类测试 | 5/5，退出0 | auth5_scopes_cleanup_test.py |

DROP与500故障分别运行，避免一种失败掩盖另一种的返回码。故意DROP失败的本次残留库
由统筹只按实际成功CREATE归属删除；这是预期的故障注入收尾，非正常清理通过证据。
其余三种模式均无需统筹保底清理。三处无关500这次确实在调用方失败，不能将故障运行
中的28/3描述为正常矩阵未通过；正常31项和实际权限效果均已通过。

十项RO前后六组业务数据完整相同、同S/同目标/同body ALL效果及异步job仍已核对。
新脚本在CREATE成功后登记资源，main消费清理结果、保留原业务异常，窗口初始化也被覆盖。
停止/启动/删除/改参的已有不变断言及正确cpu=2基线已回填。
源码SHA256：`3b633f5770ea11bf362bf6a39aa509511067efc4bbdfcbac6beef7d5737f2e81`。
共享helper无改动，不重复A/B/C1、旧49/19/7及Go/Portal整套；用户报告的49项未由统筹重复跑。

仍有一个**非功能小项**：`tf/template/main.tf`实际fmt-check=0，但新建模板所用
`tf/v2/main.tf`仍fmt-check=3。新增检查只覆盖前者，报告“模板fmt通过”不能代表后者。
这不影响已通过的实际导入/build/权限和清理；校正要求见`R6E-W2-C2-FORMAT.md`，
直接并入R7原W2任务，不再单独派一轮、不重跑完整权限矩阵。整份格式交付未声称全过。

下一步见`docs/coordination/workers/ROUND7-IDENTITY-CANDIDATE.md`：仅原W2/原W4，
真实回环身份后端、同源中文Portal和真实浏览器联调；W1/W3不返工，不新增worker/分支。
4190、现网、真实库/已有Keycloak/集群/网关均保持，NAS/PTY/IDE仍待现场。

## 前次：71adca5的验收记录（历史）

2026-11-16。原W2提交`71adca5`已导入集成分支`27379f2`。本次只使用官方Coder
v2.38.7、自己的随机PG库和内置Terraform provisioner；未启动新的Keycloak，未操作集群、
真实账号或已有服务。W1/W3/W4及A/B/C1维持已通过结论，不返工。

## 已确认的权限效果

- 实际复跑C2原29/29，worker退出0；独立15/15通过，正常运行不需要统筹保底清理。
- 同一合成owner S签发精确RO/ALL scopes与一小时lifetime，实际身份相同；成员A用相同
  RO scopes可以读取自身和自己的workspace，不能读取未共享的B workspace。
- 跨owner读取实际workspace/build/非空cpu=4参数成立。10项写入均由同一S、同目标、
  同完整body做RO/ALL对照，不用无效请求或不存在的对象充当授权拒绝。
- 统筹在每项RO请求前后独立读取本次随机库的workspace、build、参数、template、
  templateversion、用户业务字段，六组完整快照逐项相同；ALL的效果与异步job成功均核对。
- 改名、用户资料、模板资料三处官方500确实包含结构化授权错误，数据未变且ALL成功；
  单列固定上游的错误码兼容差异，不将500一概视为权限拒绝。
- 本次改规格对象是S的`svc-main`，**cpu=2→6**；cpu=4属于成员A的跨owner读取对象。
  worker报告中的“改规格前仍cpu=4”应改为2。

正常证据：`target/review-round6-auth-finish/c2-2ab8caf0/review.json`。
worker源码SHA256：`7c054f081c9e079d4dffdcc59e8e70197658ec531555d2d2855bff27a878b04c`。
统筹只增加独立观察，没有修worker实现、改变正常请求或代做正常清理。

## 两类尚未关闭的收尾问题

1. **清理覆盖与失败返回。** 新入口的finally捕获DROP异常后只打印，成功路径已return 0，
   导致清理失败仍报成功。另外CREATE成功后、进入try前的tf目录/配置准备失败，会漏清理。
   实际注入DROP失败后原29项仍过、入口仍0、自己的库残留；在CREATE成功后注入tf目录
   创建异常，也留下本次库。统筹已分别只删除明确观察到成功CREATE的本次库，无残留。
2. **500分类存在假阳性。** 源码三处用整段响应的字符串包含判断。将真实RO的500响应
   替换为`message`提及`rbac: forbidden`、`detail`明确是数据库连接故障的结构化响应后，
   原29项仍全部通过。必须解析detail并识别固定版本的真实授权错误，补相应反例。

组合反例：`target/review-round6-auth-finish/c2-747e8550/review.json`，原29/29、入口0，
独立11/15；三处误判与DROP失败返回检查均失败，统筹保底清理仅本次库。
初始化反例：`target/review-round6-auth-finish/c2-63ac60a5/review.json`，注入OSError成立，
库未自动清理，独立1/2。组合反例已证明本版问题；修回后验证DROP非零应单独注入，
不要依赖另一个分类失败恰好导致的非零来掩盖清理问题。

## 验证范围与小项

- 共享启动helper只新增`oidc=None`分支，原OIDC路径结构保持。实际来源回归19/19、
  既有清理回归7/7退出0；不重跑A/B/C1整套和无关Go/Portal。
- 新增内嵌v2 Terraform fixture真实导入/build成功，但`terraform fmt -check`返回3，
  顺手格式化即可，不是模板功能不通。
- 最初独立观察`c2-20c5fb73`原29通过、独立14/15，原因是统筹只允许裸授权detail，
  漏计模板接口合法的事务包装前缀；按固定源码确认后修正观察器并重跑为15/15。
  该次是观察器分类过窄，不算worker权限失败；旧证据保留。

下一步仅原W2按`docs/coordination/workers/R6E-W2-C2-FIXES.md`收尾，不新worker/分支。
C2权限功能已确认，整批尚不关闭；真实NAS、PTY/IDE、生产凭据及部署仍待联合验收。
