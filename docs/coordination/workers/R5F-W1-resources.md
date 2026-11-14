# W1 修订提示词：让分配与实际用量可信

先读 `/home/jay1an/coder/development/docs/coordination/workers/ROUND5-FIXES.md` 和 `docs/reports/COORDINATOR-R5.md`，从 **`coordination-round5-review-v1`** 使用独立分支 `worker/w1-round5-fixes`。旧成果保留，不新开 worker/子代理。范围仍只有 Lab Resources 和其部署清单，报告 `docs/reports/W1-R5F.md`；统筹不代修。

统筹已运行 `python3 scripts/review/run-r5-probes.py --section resources`，9 个场景全部失败。请修实际 producer，不能只改假数据或把断言改成当前错误行为。

1. **Quantity/requests 正确性**：常见 `125000000n` 应为 125m，目前解析失败；普通 init 运行时已有 sidecar 仍占用，测试应 2350m 而不是 2100m；两个有效 resize 后容器应加总 5000m 而不是取最大 3000m。解析失败不能静默计为 0，负值/溢出/超过 JS safe integer 拒绝或降级。优先复用匹配当前 Kubernetes 版本的官方 Quantity/PodRequests 组件，可给独立 module 增加必要的固定版本依赖；不要为“仅标准库”继续手写近似调度算法，也不升级集群或导入完整 Coder。
2. **原始时间**：Metrics Server timestamp 必须用于逐节点 observed_at/fresh_until，检查过期、未来和节点重建；过期用量为 null，不能把请求时间标成样本时间。全局来源在某节点缺失/失效时不能仍 fresh，相关计算汇总 unknown；GPU 采集失败和缺样本也须准确区分，fresh 不能没有能说明来源的新鲜度依据。
3. **真实 collector 兼容**：`deploy/coder-pilot/cluster-dashboard/collector/main.go` 输出 `Allocated/Unallocated/Unknown`，当前只认小写导致正常卡 unknown。按真实 producer 转换枚举，测试用实际字段，不修改旧采集器来迁就消费者；0% 但 Allocated 仍占卡。
4. **完整性**：Node/metrics/ConfigMap 分页、重复节点/样本、缺少 items、非法值必须验证；Node inventory 有 continue 不能当完成，Pods `{}` 不能变成 0 占用。两张卡只见一张（甚至 fresh sample 为空）不能标 complete 或当完整物理卡数。physical_count 与 device-plugin allocatable 是不同事实，不能用 `len(devices)<=allocatable` 作为完整证明；不健康设备减少 allocatable 也不等于物理卡消失。对不确定情况保守标 unknown，并给原因。
5. **数据边界**：HTTP 读限额须检测超限，禁止带 Kubernetes Bearer 跟随重定向；限制设备计数、循环/响应规模、配置和非法 selector，不能让任意大卡数造成内存失控或让未知选择规则变 false/0。核对所有 GPU 显存范围，不能溢出为合法值。
6. **交付清理**：移除已提交的 `services/lab-resources/lab-resources` 构建二进制并加入合适忽略规则；gofmt 当前未格式化的 5 个文件。清单只交离线版本，说明 API Server Service/endpoint 和 hostNetwork 情况的 egress 依赖，不能仅凭 kube-system selector 声称能访问真实 API。不要用全放开网络掩盖问题，不 apply。

把以上场景变成正式测试，并补新鲜/过期/未来/重建、部分来源故障、无 GPU 节点、完整及不完整空列表、量值边界；报告实际命令/退出码与精确 ref。与 W2 用同一共同 ref 联调，资源展示仍只读，不更改账本/权限。root/宿主机/集群写/现网部署一律延后。
