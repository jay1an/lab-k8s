# 原W2：先修真实Coder退账兼容，再交GPU可执行契约

沿用原分支/工作树，合中央 `coordination-round15h-handoff-review-v1`，读 `COORDINATOR-R15J-REVIEW.md`。R15G并发回放与R15H原7项目标测试已独立通过，不重做旧身份/Home/整包SHA。与W1/W3同时启动，不等镜像或真实异构GPU。

## 第一小交付：CPU退账收口（优先）

端点/schema已合入中央；W3可据此开始接线。先明确本次字段/响应是否调整，交一个可执行请求/响应样例，让W3无需等你所有任务结束。

中央新增 `internal/httpapi/coordinator_r15h_review_test.go`，按正式Coder实际HTTP形状、真实pg随机库复现：

- 已删除workspace默认GET **410**，`?include_deleted=true` **200**，可读回同一owner和最新delete build。当前`Workspace()`普通读使你新入口503，无法恢复现场已删除实例。增加限于退账核验的可信历史读取，勿将任意404/410当已安全释放，也不要让正常admit因全局读取已删除对象而放宽。
- 官方build顶层`status`是failed/running/stopped/deleted等；成功在`job.status=succeeded`。实际stop是`status=stopped, transition=stop, job.status=succeeded`，delete类似；当前按`build.Status==succeeded`判断不能对应真实协议。
- `workspace_terminated=true`只能作提示，**由Policy自己用只读官方API确认最新stop/delete已经成功**，不能把核验责任交给持有Kube凭据的Runtime，更不能让Runtime拿Coder管理凭据。原始reservation对应start build，后续stop/delete是不同build ID，匹配/时序需要清楚。
- 缺少controllers/jobs列表仍被当作空列表而200退账，与schema“完整显式列表”的声明不符。缺失/null/未完成查询不能代表完整空扫描。保留列表非空/上游未知/活Pod/COMMITTED/错实例/并发幂等保护。

保留并跑中央场景：已删failed实例应成功；原start成功且后来官方stop完成应成功；仍运行即使带终止提示也不退；省略查询列表应拒绝。补必要404/owner/旧build/replay等有意义边界。不要改测试期望掩盖协议差异；若选择额外官方只读端点，可扩充fixture对应的真实协议。

你负责官方状态核验和原子退账，W3负责当前Pod/控制器/Job完整列表与实例证据。用独立随机PG测试并清理，不碰现场留存的预留、账号、预算或Home。报告 `W2-R15J.md`，先交这部分提交，供统筹与W3做真实组件联调。

## 第二小交付：GPU型号契约与后端

退账小提交交出后继续原R15G主任务：型号/显存规格/整卡数进入申请、审批、Grant、原子预留、binding、Decision，给W3/W4可执行样例。不能继续只交`/gpu-types`目录或把standard/premium当型号；旧接口不能悄悄忽略新字段。当前已有T4元数据和合成库存足够做逻辑，不再以等待W1完整镜像/真实A100为前置。

先字段/样例再实现收口，W3/W4即可并行接线；不必等整批后端完工。剩余环境版本启动门与revoked/deprecated实际接线按原任务保留，不以静态文件代替正式记录。缺下载交W1唯一队列，禁止现场写/root/导入。
