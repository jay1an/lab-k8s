# 第五轮统筹验收清单

**最新：R5J本机集成已通过**，见 `docs/reports/COORDINATOR-R5J.md`，定位 `coordination-round5-integrated-v1`。当前用户网页联合验收，界面标识/中文微调列在 `PORTAL-REVIEW-R5.md`；真实官方Coder、集群、PTY/IDE及NAS现场项仍未执行。下方旧状态为历史记录，不能覆盖本结论的具体范围。

最新状态：原24项已经关闭，实际共同链路仍有少量接缝，详见 `docs/reports/COORDINATOR-R5F.md`。当前补修基线 `coordination-round5-joint-review-v1`，按 ROUND5-JOINT 执行。以下项目只有全部证据满足才勾选，旧失败记录不代表修订后仍未关闭。

四方初稿已合成并完成第一轮统筹复验，结论为**未通过**，具体通过项/24 个失败场景见 `docs/reports/COORDINATOR-R5.md`。修订以 `coordination-round5-review-v1` 开始；统筹负责指导、审查和复验，实现由原 W1–W4 完成。4185 中文演示可看布局，不能当真实数据或 IDE 连接通过；4182 本次探测未响应。

## 收件与共同集成

- [x] 四份 `W<n>-R5.md`：独立分支/工作目录/commit，已执行检查和未执行项清楚；没有覆盖旧 worker 或 main。
- [ ] 只修改各自归属目录；没有上游 Coder fork、现网操作、凭据或打包完整源码。
- [ ] W1/W2/W3 成果合成后给出共同 ref；W2 在该 ref 完成实际生产 wiring，W4 的 LiveApi 测试也对同一 ref。
- [x] 新 schema/示例/codegen 检查通过；v1.1 原 schema 与 Runtime/Storage 证据/配额语义未漂移。

## 用户页面

- [ ] 自有 Portal 各用户/管理员页面中文，包括弹窗、空态、错误、表单校验、预览/评审提示及无障碍名称；软件/GPU 专名和命令保留原名。
- [ ] 桌面及 390px 实际浏览器检查，有截图与可访问回环预览；导航/刷新不丢失显式演示模式。
- [ ] GPU 以型号、单卡显存、卡数为主，等级标签为辅；多卡显存不当单卡，Premium/Scratch 未开放不虚构。
- [ ] 所有计算节点的 CPU/内存/GPU 已分配、余量和实际使用可比较；控制/临时存储节点独立标记、不会加入计算汇总。
- [ ] 已分配但 0% 的 GPU 仍占用；未知/过期显示原因与原观测时间，局部来源失败不会虚构完整总量。
- [x] 本机模拟上游场景下，本人工作区及六种连接状态明确；未配置/停止/断开/不健康不会假成功；SSH只提示已复制，桌面交接明确。真实IDE仍待现场。
- [ ] 保留申请/审批/授权/存储与用户原有入口；Advanced 不自动成为管理员，Home Ready 不等于可启动。

## 数据与权限

- [ ] W1 对全部已绑定非终态 Pod 的有效 requests 聚合，含系统/其他负载、Pending、init/sidecar/overhead/适用 resize；分页失败不报 0。
- [ ] 卡数分配来自 requests，具体设备分配来自可信 PodResources 对应；不凭 GPU 利用率或显存判断空闲。
- [ ] 容量/可分配/已分配/实际用量/个人额度明确区分，资源展示不写入账本或改变授权。
- [ ] 节点角色/调度资格真实或 unknown；freshness 独立，缓存不续写旧样本时间；summary 不漏掉坏节点再算总量。
- [ ] 匿名/失效会话拒绝，所有有效登录角色可看资源；工作区/连接限本人，admin 也不能通过本人接口越权；跨用户 404。
- [ ] 只返回过滤后的资源视图，不泄露用户/Pod/namespace/IP/目录/进程/GPU UUID；Cookie/service token 不出现在 URL、命令、页面、日志或响应。
- [ ] 连接目标受公开主站/应用域名白名单约束，恶意 URL/slug/重定向拒绝；浏览器无法调用新内部采集入口。
- [ ] 资源依赖/官方 API 失效与空列表区分，live 无 fixture 回退；跨用户缓存和过期请求不会串号。

## 可在本机完成的真实链路

- [x] 实际 Lab Resources → Lab Policy/独立 PG → W4 实际 LiveApi；上游 Kube/遥测使用 HTTP 模拟且标注。
- [x] W3 实际 HTTP 适配 → 本人 workspace/六连接 → Policy → LiveApi；上游 Coder 使用 HTTP 模拟且标注。
- [ ] 原 R4 安全及申请/审批/额度/存储/生命周期相关回归通过；受影响 Go 模块测试/vet、前端 contract/fixture/type/test/build、改动模板 fmt/validate/计划检查通过。
- [ ] 报告记录精确 ref、实际命令/退出码、响应/schema 证据、截图；模拟不能写成实际 IDE 已连接。

## 留给用户和统筹联合验收

- [ ] 最小 RBAC、ServiceAccount/网络、collector/节点选择配置离线审查；部署与回滚清单可审阅。尚未 apply。
- [ ] 固定官方候选的 Cookie/登录回跳、TLS/CA/应用子域、WebSocket 及内部网络通过。
- [ ] 网页终端输入/缩放/重连；JupyterLab 内核 WebSocket、保存和停止重启读回；浏览器 VS Code 打开 Home 与终端。
- [ ] 桌面 VS Code 原生扩展安装/登录/远端目录（含用户 Mac），SSH 和 owner 端口预览；账号之间互拒。
- [ ] 真实节点/逐卡/工作区分配与实际观测对账；停止后确认释放仍准确；真实 NAS 到货前不宣称其容量/性能/故障验收完成。

上述现场项未经执行一律“待验收”。root、宿主机和集群写继续按 `PRIVILEGED-OPERATIONS.md`，不能因为本机测试已过自动部署。
