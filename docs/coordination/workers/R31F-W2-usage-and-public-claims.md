# 原W2 R31F：固定接口、整体时限与公共卷服务端批准

沿用原树/分支，仅修本轮范围，保留并行改动，不新开worker/自动发消息。先读 docs/reports/COORDINATOR-R31-REVIEW.md 和 docs/coordination/R31F-SHARED-CONTRACT.md。中央R31未合流/未上线，现网仍R30K；用户B一个工作区正在运行，不得为了验证启停/重建它、操作真实库/Secret/个人文件/NAS。原单项测试已过，不重跑历史全矩阵/全量SHA，不root/部署/下载新镜像。复现脚本位于中央 /home/jay1an/coder/development/scripts/review/；在中央运行或使用绝对路径，可用--w1/--w2/--w3/--w4指定工作树（producer-boundaries用--source）。修订及报告做本地Git提交，不推main。

先交小契约修订：保留你现有响应gpus数组，添加gpus_status，区分已确认0卡与采集失败；内存字段保持usage_includes_cache。明确metadata同名状态及数字bytes单位，W1改成你已公布的平坦格式，W4按实际响应适配。不要三方各造不同对象。

中央随机PG：你的原R31目标和flat正对照通过，实际W1 payload被判全unavailable；缺build/agent、CPU source.status=unavailable带数字、零CPU limit均被当fresh，首次WorkspaceBuildInfoOwn没有5s deadline。具体修：
- 第一条上游调用之前建立整次5s上下文，覆盖build读取+metadata；有限候选和既有RO身份不变；
- 当前build/Agent ID必须存在、合法、精确关联，缺失不接受；保留旧build已拒绝行为；
- 尊重各子源状态，不能把source unavailable/unknown带残留数字升fresh；limit必须>0或显式unlimited，数字/单位/关系严格校验；GPU有效行继承真正观测状态，失败行清空无效数值，空数组不能独自表示已核对0GPU。不会以metadata决定授权。

NAS是实际缺口：store/runtime.go仍给所有owner写死volume_claims=[Home,datasets,models]，你的产品没有public_volume_claims字段，而W3新准入依赖它。补最小服务端受控owner→固定models/datasets映射（默认空），把真实Decide序列化输出接到W3同名字段。只批准本次核验A/B，不从模板/user JSON相信claim，不默认给所有人。配置解析、PG/decision接线、启动配置引用和合成样例必须齐全；不只在文档声称已授权，不新建复杂审批系统/不碰真实配置。

运行中央：python3 scripts/review/r31-review.py --part policy（先--part producer生成W1实际JSON）。原TestR31通过；中央7子例当前2过5失败，无skip。另补实际Decide→Runtime合同测试，含获准A/B/未获准owner/错误claim/缺配置及有Home的公共只读正例。字段缺失不得退成旧宽泛allowlist允许公共写。
更新docs/reports/W2-R31F.md，先交契约与批准配置说明；实现可与W1/W3并行，最终与W1真实产出及W3联调。
