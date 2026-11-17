# W1：补齐真实 GPU 信息，保持轻量交付

你是原 W1，沿用 `/home/jay1an/coder/worktrees/w1-platform-storage` 和原分支，不新开 worker/分支。检查并保留自己的未提交改动，安全合入中央标签 `coordination-round12-start`。统筹只合流、部署和验收，功能由你实现。

## 当前情况

官方 Coder 2.38.7、Policy、Resources 和中文 Portal 已在独立候选集群运行；三节点为 lab-control-01、lab-t4-01、lab-t4-02。两个计算节点各登记2张 Tesla-T4，但没有运行新的 GPU 遥测采集器。Resources 的物理数量、单卡显存和利用率为空，这是用户看到“物理 GPU 未知”的原因。旧遥测和旧平台已经停用，不恢复它们。NAS 是集群外部设备，不作为 Kubernetes 存储节点。

用户要求快速做成功能和真实测试；本轮不做例行 SHA 对账、不重做完整发布包、不重跑旧 R6—R11 全套矩阵。

## 你的任务与文件

只改 `services/lab-resources/`、`deploy/lab-resources/` 和你的 `docs/reports/W1-R12.md`。

1. 补齐现有 GPU 只读采集链，优先复用已有采集器/协议。交付可部署的新采集器或适配及必要清单：每个物理 GPU 的稳定标识、真实型号、显存总量/已用、利用率、采集时间；物理总数来自真实设备清单，不能用 nvidia.com/gpu allocatable 直接冒充。
2. 单独保留 Kubernetes 的整卡分配数量；“利用率为0”不等于可再分配。显存容量用真实采集值，不把 T4 硬编码成固定16GiB。
3. 现有 API 字段基本够用，优先不改共享契约。模型汇总由 W4 按节点设备清单聚合；若确实缺字段，先在报告中给出最小新增建议，别私自改冻结契约。
4. unknown / stale / unavailable / fresh 语义准确，无采集就 unknown，旧采集确实过期才 stale。节点清单、requests、metrics 与 GPU 遥测分别判断。
5. 新采集器不能消耗一个 GPU 资源配额、影响调度或依赖 privileged/宿主控制 Socket。列出实际所需的最小设备访问及权限；不能做到的就明确写待联合验收，不能放宽工作区安全规则。
6. NAS 作为外部 NFS/存储服务，不增加“NAS Kubernetes 节点”。Scratch 仍未开放，保持原状，不在这轮实现/启用存储生命周期。

worker 不 sudo，不创建/修改集群、节点标签、真实库或 Secret，不启动旧平台。只读盘点可以做，但不读候选私有账号文件/凭据；真实部署由用户和统筹执行。

## 怎样算完成

测实际采集输出/解析、四张物理卡与调度分配分离、采集缺失与过期。没有设备访问时使用明确的最小 fixture，说明哪里还没实测。不需要通用框架或完整发布封装。提交代码、相关测试结果、一份短报告，指出统筹上线时需要的操作。W4 同时改资源页，保持现有 API 形状，避免彼此等待。
