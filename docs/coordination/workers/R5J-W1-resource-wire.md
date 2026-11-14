# W1：修真实资源服务的最后接缝

读取 `/home/jay1an/coder/development/docs/coordination/workers/ROUND5-JOINT.md` 和统筹 R5F 报告。从 `coordination-round5-joint-review-v1` 使用独立 `worker/w1-round5-joint`，只改自己的 Lab Resources/离线清单，交 `docs/reports/W1-R5J.md`。原 9 个探针和格式/构建已通过，不重做整套模块。

1. 实际跨服务的健康 GPU 源返回 `sources.gpu_telemetry={status:fresh,observed_at:null,fresh_until:null}`，W2 因而正确拒绝为 503。**全局来源必须由完整逐节点来源综合状态与原始时间**，fresh/stale 要有有效观测依据，fresh_until 取保守的有效时间；不能用响应时间刷新旧样本，也不能由 HTTP 200 推断所有节点最新。GPU、metrics、allocations 的状态与 nullable 汇总保持一致；缺一节点、过期、未来/重建、零 GPU 等情况均有明确口径。
2. `cpuMillis("123456789n")` 目前因非整数 millicore 被拒绝；真实 Metrics Server 常见这类量值。按 Kubernetes Quantity.MilliValue 的向上取整口径应为 124m，覆盖 n/u/m、小于 1m、十进制、边界/溢出。建议使用匹配版本官方 Quantity，避免继续以只支持恰好整除的手写解析宣称兼容；必要固定版本依赖可以加在独立 module，不升级集群。不把非法量值变 0。
3. 物理卡数/完整硬件清单与 device-plugin allocatable 继续分开：有两张物理卡但只有一张可分配时，不应仅因 `len(devices)!=allocatable` 就丢掉已知硬件。若原样本不足以证明完整则 unknown 并说明，不能为了通过测试硬补卡/索引或把已知无 GPU 永远标未知。按真实 collector 能证明的事实设计回归。
4. 加真实源码服务→W2 的共同测试，复用 `scripts/review/r5-cross-service.py`；不要把健康数据改成 unavailable 来绕过 W2 校验，也不要让 W2 接受没有时间的 fresh。你负责修 producer，W2 修 consumer 的错误映射/数字校验，文件不交叉。

交补修 commit/永久回归；对共同 ref 再运行实际链路。CPU `123456789n` 应得到整数 124m，健康资源 GET 与实际 LiveApi 成功，部分故障仍保守 unknown。原 24 项及模块 test/vet 不回退。root/集群写/部署不执行。
