# 原 W2 R34F：修已复现的迁移闭环

沿用原会话/分支，接fea4039/0aa2959。读中央 `docs/reports/COORDINATOR-R34-REVIEW.md`。原两测试及真实Admit门控已通过，不返工GPU/旧业务。本任务继续原迁移入口，不扩成整套新系统。

中央 `python3 scripts/review/r34-migration-review.py --w2 <你的树> --w3 <原W3树>` 已在自有随机PG复现：

- `switch` 后Home PROVISIONING，真实 `ClaimStorageTaskKind(...,"longhorn",...)` 返回nil；Runtime只处理领取任务，不会自行READY。切换需原子建立正常任务/当前租约、初始化与真实容量报告链，清理旧后端相关证据，允许正常链最终READY，不直接写READY。用实际领取/上报测试贯通，不只断言字段。
- `begin`接受另一owner的canonical claim：目标claim须等于 `model.HomeClaim(owner)`，校验原身份/容量保持，错误owner前置拒绝且不改库。
- begin/switch没有审计，计数1→1。给每次状态变化记录操作者/原因和前后证据；保留失败/中止记录，不能用可被重试删除的checkpoint替代审计。
- CLI `plan`在空库会创建35张表（`store.Open`自动Migrate）。plan/status必须只读连接，未准备schema时只读拒绝；schema准备单列显式步骤。不得靠“真实库已迁好”掩盖只读语义。

同时修正文档接线：新门控位于Policy Admit，当前现网旧Policy不包含它；不能只跑CLI就宣称迁移中已阻止新写。列明先更新Policy/schema27再begin的依赖；镜像准备/部署由统筹做，不在worker现场执行。W3目前stub不兼容你的真实输出，由W3修改；尽早交修订契约/小提交，不等待整包。

保持管理员登录/角色、r22a/r22b状态及原100GiB/UID/GID；失败/abort不能在canonical PVC仍未恢复时误开放旧Home，写清与W3的检查顺序/保留门控的续接办法。CLI接口若变化，给W3一份准确JSON/命令，勿要求其猜字段。

复用中央overlay/原测试，新增链必须实际执行无skip。W2负责自身测试与只读目标；W3 adapter未修时单独标为对方待接线，别为全绿放宽判据。自有PG，禁止root/kubectl/真实库/账号/Secret/盘/NAS写、下载/镜像构建。不新worker/自动消息/全SHA/旧矩阵。报告 `docs/reports/W2-R34F.md`，本地提交不push。
