# 原 W3：只修真实官方模板导入，不重做 Runtime

复用原工作树/分支，合入中央 `coordination-round15g-live-import-v1`，先读 `docs/reports/COORDINATOR-R15G-LIVE.md`。上一轮 Runtime UPDATE 与静态规则已验收并上线，不再重写，也不重新构建控制服务。W1/W2/W4 的 R15G 可与你同时执行；本任务无需等型号接口或新环境镜像，不新增 worker。

## 真实失败

官方 v2.38.7 在候选实例执行当前完整模板导入，三个 provider 离线 init 成功，模拟 start 的 plan 进入 `data.external.lab_policy_admit[0]`，helper 拒绝缺少 `CODER_WORKSPACE_ID/CODER_WORKSPACE_BUILD_ID`，因此没有 template 对象、未开 CPU pool、没有工作区 Pod。

当前 `local.template_preview` 只判 transition 空/null，`gate_enabled` 只按 start 等字符串，错误地把官方导入当真实启动。导入会实际模拟 start/stop，而八项 mock 没测这个上下文。可读中央脱敏证据 `/home/jay1an/coder/development/target/prepare-cpu-r15f/evidence/template-import-failure.txt`；不得读 private/真实账号或连接候选集群写入。

## 完成交付

1. 在本机隔离随机库使用现成官方 v2.38.7 binary、Terraform/providers、完整当前 CPU 模板复现真实导入，先确认官方传入的可信元数据及导入和实际 build 的区别。修改受控模板/发布器处理导入，不能只修 mock 或在导入命令临时传绕过标志后交另一个模板。
2. 导入可规划成功；实际 start 必须仍执行真实 gate、无 Home/未授权/缺失或不完整 build 身份必须失败，不得把用户表单/模板公开参数/缺环境直接当成 `allow=true`。任何预览占位信息不得生成可用的真实 binding/预留，也不得使真实 Pod 落到共享/预览 Namespace。必要的只读上下文识别须给出可信来源和失败路径。
3. 真实 stop/delete 不调用新预留；增加带已有 state 的停止/删除验证，不能仅用空 state 的 count=0 证明销毁可用。保留现有 CPU/目录目标测试和 Runtime 已过检查。
4. 首选仅修改你负责的模板/发布路径。若确实必须改变 Policy helper/wire，先交精确接口和原因给统筹，避免与正在改 GPU 的 W2 互相覆盖；不要未经集成就写其目录。不要重做身份/Home、旧全套矩阵或整包 SHA，不下载大镜像。
5. 交一个可以被当前 publisher 原样消费的修订，包含真实官方导入 job succeeded 的本机证据及上述失败边界。随机库/进程/会话按原约定清理。报告 `docs/reports/W3-R15G.md`，明确哪些实际执行、哪些还待现场。

worker 不执行 root/集群/真实数据库/模板发布/节点导入/网关写。统筹验收后直接继续现有 CPU 镜像的真实生命周期。
