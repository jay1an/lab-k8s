# 原W5：只验本轮新边界，CPU连接不重跑

继续自己QA工作树/分支，不改产品。R15N报告已读，CPU实际网页终端（通过WebSocket回传确认执行）、SSH、VSCode工作台与Home均由统筹验证通过，不再复跑旧CPU/认证/全镜像矩阵。截图/脱敏结论见中央 `docs/reports/COORDINATOR-R15N-LIVE.md`；不自行读private或访问现场。

## 先准备，按对应ref复测

- **W2**：你的单卡刷新用例通过不覆盖一单多卡，中央新两反例失败：total4/一单2卡返回available3；capacity缩到0后合法释放受CHECK阻断。用 `scripts/review/fixtures/r15n-refresh-boundaries_test.go.txt`，等新ref后复跑，加少量握手并发Refresh/Admit/Release、真正observed_at过期/倒退、外部占用与同Pod双计数保护；核对ledger/卡数及terminal状态，不SQL改state冒充释放。
- **W2/W3**：等内部Decision与admit相同gpu约束的小契约，复核实际helper字符串输出、Terraform和最终PodSpec消费者，类型ID不等于硬件label，CPU兼容、伪造/缺失selector拒绝。不只比对sample字符串。
- **W3**：Jupyter CPU profile独立于GPU；检查确实0卡、无GPU调度配置；同源路径需要实际Jupyter静态资源、登录跳转和kernel WebSocket，不把HTTP首页200当完工。W3交小commit即可验，不等其GPU全部完成。
- **W1**：r15k CPU工具镜像双UID/只读根已经过，不重算大SHA或重下。只验新交接脚本默认不执行、范围仅一镜像、准确alias和架构、失败不清共享缓存；CUDA若无真实设备只标工具/导入通过，不伪称GPU推理已测。

四人可同步开始，等待上述具体ref后各自交结论，不把等依赖写成完成。交 `docs/reports/W5-R15P.md`，可分批；实际命令/exit/未验证列清楚。

只用新建并最终DROP的随机回环PG和自己的容器缓存；没有sudo、kubectl（含只读）、真实库/Secret/kubeconfig/.kube/private/个人Home或现场SSH，不导入/部署，不新增agent或自动发消息。用户实际CPU验收工作区正运行，禁止触碰。
