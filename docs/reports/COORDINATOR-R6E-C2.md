# C2验收：权限矩阵通过，实验收尾待修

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
