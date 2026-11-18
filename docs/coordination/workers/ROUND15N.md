# R15N：CPU真实Pod与Home已跑通，先补Agent网络；GPU继续独立

**原W2、W3、W5可同步发送下列提示词，不新增worker。** W1/W4本轮不返工。

共同CPU产品 `9272516`（W3 e9c346e→47377d1、W5 d6cfd94→9272516）；现场控制镜像已导入并由统筹更新。W2GPU仍在原分支，不混入CPU发布。

| worker | 立即做 | 先后依赖 |
| --- | --- | --- |
| [W2](R15N-W2-authoritative-gpu.md) | 准入事务内GPU能力再校验、可信容量刷新、内部调度约束契约 | 不等CPU/新镜像；先交可执行契约与样例给统筹，供W3后续消费 |
| [W3](R15N-W3-agent-connectivity.md) | **先**修实际CPU Agent下载/连接的网络接线 | CPU部分不等W2；完成独立小提交后，再按W2内部约束做GPU调度消费，不等其整批测试 |
| [W5](R15N-W5-incremental-qa.md) | 读取脱敏证据，准备最小Agent/GPU准入复测 | CPU复测等W3具体ref；GPU复测等W2具体ref与实际约束，分别交结论，不互相等待 |

W5 R15M的旧GPU预留层反例已由统筹应用到W2 `180e8bc`：一成功200、一拒绝409、活跃预留1、available0，通过。无需再次以旧f8b4a53结果要求重复修复同一问题。当前新发现的是事务内漏查whole_card/tier/mixed_card_node，三项有新失败复现；真实容量和调度消费者仍未接。

统筹继续现场CPU生命周期/保数据核对；Agent未连接就不能声称终端/IDE通过。root、节点导入和现场操作仍由用户与统筹完成；worker不读private、不kubectl（含只读）、不真实DB/Secret/NFS/网关操作，不新增agent或自动消息。
