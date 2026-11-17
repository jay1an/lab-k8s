# R14：容量真正生效与真实试点

共同起点 `coordination-round14-start-v1`。仍用原四位，不新增worker；可并行实现，统筹合流验收/准备实际包，root与现场写留用户和统筹联合执行。

先读 [共同契约](../../../contracts/R14-HOME-QUOTA.md)、[W3最新验收](../../reports/COORDINATOR-R13H.md)、[联合执行顺序](../JOINT-HOME-R14.md)。实时只读基线 [r14-live-readiness.json](../fixtures/r14-live-readiness.json) 不含凭据。

| Worker | 当前任务 | 文件范围 |
| --- | --- | --- |
| 原W1 | [硬配额调整与维护重绑](R14-W1-home-resize.md) | lab-storage、scripts/storage、deploy/storage |
| 原W2 | [保存额度→真实任务→实际回报](R14-W2-quota-tasks.md) | lab-policy DTO/store/API/migrations |
| 原W3 | [Runtime/Home接线与CPU试点执行包](R14-W3-runtime-pilot.md) | lab-runtime、候选部署、publisher小修 |
| 原W4 | [目标/实际容量与异步页面状态](R14-W4-quota-state.md) | lab-portal |

W2生产内部兼容扩展，W1/W3消费，按契约在自己的模块实现，不能四人各自重命名字段。共用公共接口优先保持不变。现场当前100Gi是用户预算，不是程序常量。

只跑目标流程和必要回归，不做例行整包SHA/重新下载旧镜像/重复完整认证矩阵。不读live私密、不重播A0/A1、保留既有任务/身份/数据。需要真实Secret/镜像/证书由统筹注入具体包，不能因此省略可执行逻辑。
