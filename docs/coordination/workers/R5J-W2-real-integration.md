# W2：修错误/数字边界，并以真实 W1 完成联调

读 `/home/jay1an/coder/development/docs/coordination/workers/ROUND5-JOINT.md`、统筹 R5F 报告。从 `coordination-round5-joint-review-v1` 使用 `worker/w2-round5-joint`，范围仍 Policy，排除 W3 包；报告 `docs/reports/W2-R5J.md`。你的生产 constructor 已真正接线，原 5 个场景通过，保留这些成果。

1. W3 新的 `coderaccess.ErrInvalidRequest` 未映射，实际 `/workspaces?cursor=invalid-cursor` 返回 503，按输入错误应为 400。安全识别 sentinel，保留 NotFound→404/其他上游故障→503；不能把错误字符串当接口或把服务凭据失败当用户未登录。
2. 统筹新数字边界探针按实际 presence→decode→validate 执行：`summary.capacity.cpu_millis:null`、`summary.allocated:{}`、`summary.allocated.gpu_cards:null` 三个非法输入均被接受为 0。补齐原始结构/类型和所有向量/usage 数字字段：键存在并不代表允许 null；外层向量整体 null 合法的场景与内部字段缺失/null 必须区分。严格遵从冻结 schema，不能依赖 Go int 零值填补未知；不要只修这三个字面例子。把新探针转正式回归，代码/契约不漂移。
3. 共同测试必须使用**实际 Lab Resources 二进制**。你现有 `r5-live.py` 的 W1 仍为固定例子 fake，工作区 agents 为空，未覆盖健康 GPU producer 或 IDE；允许保留局部构造器测试，但新增的完整证据须与真实 W1/W3 同 ref。统筹 `scripts/review/r5-cross-service.py` 已复现健康资源 503、但遥测故障反而 200，这是 W1 全局 fresh 没时间，W1负责修。**保留你的 fresh 语义校验，不放宽来掩盖 producer 错误。**
4. W1补修合成后，协助 W4 驱动实际 LiveApi；成功/无会话401/非本人404/错误cursor400/完整和部分来源故障/停止与未配置应用均真实经过 constructor 与公开 handler。导出成功响应按 schema+format 校验，日志不带凭据。三接口成功不等于真实 PTY/IDE 已连通。

从当前共同基线可先修消费者/测试，统筹收到双方提交后给最终 ref 再补联合结果。原完整 Go/PG/helper/公开接口及 24 个场景回归；临时探针与普通测试串行，使用隔离测试数据库，不改现网。交 commit、`W2-R5J.md`、实际命令/退出码/共同 ref/未执行项；root、集群写、部署一律延后。
