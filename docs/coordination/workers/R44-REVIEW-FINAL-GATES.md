# R44 第二次复审交接

本轮 W2 和 W3 各交一个独立修订。统筹在本机模拟接口复测后再合流冻结，W5 使用冻结后的版本。W1 校外 VPN 独立推进。首个校内 CPU 账号仍按已批准的试点步骤现场执行。

## 发给 W2 · 额度冲突、服务入口和实盘交接

沿用 `w2-round6-auth-evidence`，起点 `8a3511a`。新版已补公共与内部认证头、`NOT_CONFIGURED`、namespace readiness。统筹回放管理员 `PATCH /admin/users/{uuid}` 返回 409，脚本继续执行并报告 `limits_applied=true`。额度 PATCH 只接受 HTTP 200，回读对应用户与批准额度才进入后续步骤。首轮批准范围只含 CPU、内存、工作区数量和 Home，GPU 与 Scratch 均为 0。明确区分 `POLICY_URL` 公共 API 和 `RUNTIME_URL` 内部监听，Storage 登记也走内部服务入口并使用 Storage 凭据。授权请求采用受限目标和拒绝跳转的客户端。

namespace readiness 对照目标 UUID、`coder-u-<uuid>` 及标签。Home READY 需要核对相同 owner、Longhorn backend、期望 claim 和实际 Bound PVC，可把 PVC 观测明确交给统筹操作单，报告区分 API READY 与实盘验证。回归覆盖双入口、409 零后续写入、身份冲突及成功重跑。交 R44 报告、命令和实际提交。

## 发给 W3 · 实际请求模式、逆补丁和删除前置条件

沿用 `w3-round6-joint`，起点 `b7a026a`。统筹假 `kubectl` 实测目前默认就发 `patch`，独立 `--dry-run` 只打印计划；回退使用已反向生成的 entry，`plan()` 再交换一次，导致已修改对象被误判 `skip`。改成默认只读、`--dry-run` 实际发带服务端 dry-run 的请求、`--sync` 才能持久写入。用互斥模式或明确优先级保证 dry-run 永远只发试算。正向按准入先、Runtime 后；逆序恢复每项从 live 保存的原始字段值，包含列表顺序。每一条实际正向和逆向 JSON Patch 都应带对象 UID 与字段旧值测试；覆盖已完成跳过、部分完成恢复、并发修改、对象替换、操作记录和精确回读。

出网撤除单独交付。统筹用本机模拟 API 捕获了真实 kubectl 的 DELETE 请求，`delete -f` 在文件包含 `metadata.uid` 时仍无 `preconditions`。复用 R43 `target/r43-gpu-field.2jcJk8et/field.py` 的明确 `DeleteOptions.preconditions.uid`，用模拟 HTTP 检查真实请求体与替换冲突。保留到期注解的现场执行器边界和中央 R43 的命名防护。生产对象写入留给统筹。

## 发给 W1 · 校外 VPN 候选校验

沿用 `w1-platform-storage`，起点 `5157d69`。已有 ACL 通配场景、学生真实输入及备份 RPO 的改进可复用。统筹回放包含通配 `grants` 的策略时，验证只读 `acls` 且继续接受。对 `grants` 与无法解析的匹配来源、设备别名等做实际有效权限验证，或在脚本入口拒绝未覆盖的策略并交给现网 Headscale 校验。操作单同时更新实际 `--student-id` 用法，并把服务端校验放在替换现场策略之前。备份恢复证据记录恢复任务、目标卷和成功结果。该项只影响校外扩围；R45 Nextcloud HTTPS 与 NAS 目录准备可按独立提示词开始。
