# W1 第五轮修订报告：可信分配与实际用量

- 工作树：`/home/jay1an/coder/worktrees/w1-platform-storage`
- 分支：`worker/w1-round5-fixes`
- 基线：`coordination-round5-review-v1`（`087bf3a`）
- 提交：`4c2bf84`（本报告提交在其后）
- 范围：`services/lab-resources/`、`deploy/lab-resources/`；未改 Policy/Runtime/Portal/旧采集器；
  未执行 root、集群写、部署、现网变更

## 1. 统筹 9 个探针结果

运行同分支源码，把 `scripts/review/resources-r5-regressions_test.go.txt` 临时放入包内：

```sh
go test -count=1 -run TestCoordinatorR5 -v .   # exit 0
```

9/9 通过：nano CPU（125000000n=125m）、普通 init 运行时 sidecar 仍占用
（2350m）、两个有效 resize 加总（5000m）、非法 request 不被当成 0、过期
Metrics 不再 fresh、真实 collector `Allocated` 枚举、Node continue 不完整被拒、
`{}` PodList 不变成 0 占用、两张卡只见一张不标 complete。

## 2. 修复内容

1. **Quantity/requests**：自写解析改为支持 `n/u/m` 与十进制/二进制后缀；负值、空值、
   非数字、超过 JS safe integer 一律拒绝（`effectiveRequests` 返回 invalid，不是静默 0）。
   requests 按 kubelet 语义：普通 init 期间已运行的 sidecar 计入
   `max(init+当时sidecar)`；每个容器的 spec 与 ContainerStatus 有效 resize 先取
   max、再跨容器求和；Pod overhead 与 Pod 级 resources 参与最终值。
2. **原始时间**：Metrics 逐节点 `timestamp` 作为 `observed_at`，`fresh_until=timestamp+window`；
   过期/未来/节点重建前样本 → `usage=null`、来源 `stale/expired`，汇总 unknown，
   不再用响应时间冒充样本时间。
3. **真实 collector**：接受 `Allocated/Unallocated/Unknown`（大小写不敏感），映射为
   schema 小写枚举；0% 利用率但 Allocated 仍显示 `allocated`。
4. **完整性**：Node/Pod/ConfigMap 均校验 `continue`（重复游标/不终止报错），
   `{}` 无 items 视为不完整而非空；重复节点/样本、非法卡序号、非法值被拒或降级。
   GPU `complete` 仅当样本新鲜、卡数等于 device-plugin allocatable 且索引连续；
   样本缺卡/为空 → `complete=false`、`physical_gpu_count=null`、汇总 unknown。
5. **边界**：Kubernetes 响应超过 8MiB 或重定向（含带 Bearer 的 3xx）直接失败；
   设备/样本数量上限保留；selector、标签 key、型号/权限映射在启动时校验，
   空/非法 selector 不再退化成“全部不匹配”。
6. **清理**：删除已提交的 `services/lab-resources/lab-resources` 构建产物并加入
   `.gitignore`；全部 Go 文件 `gofmt`。离线清单补充说明：API Server 需按现场
   Service CIDR/endpoint 或 hostNetwork 端点显式加 egress ipBlock，不能靠
   kube-system selector 推断（当前 10.0.0.0/8 仅为示例，需统筹替换）。

## 3. 测试

新增 `fixes_test.go`（永久测试）覆盖上述关键场景；原有 `snapshot_test.go` 继续通过。

```sh
go -C services/lab-resources build ./...                  # exit 0
go -C services/lab-resources vet ./...                    # exit 0
go -C services/lab-resources test -count=1 ./...          # exit 0
# 临时运行统筹探针
go test -count=1 -run TestCoordinatorR5 .                 # exit 0
```

## 4. 未执行 / 待联合验收

1. 未读取真实集群；所有来源为 httptest fake，真实 collector 字段、标签、device-plugin
   allocatable 与物理卡对应关系需现场核对。
2. Metrics 逐节点时间戳与窗口、ConfigMap 分页/样本上限需现场验证。
3. 清单 egress ipBlock 的实际网段、镜像 digest、Service/endpoint 形态需统筹在部署前填写。
4. 与 W2 同一共同 ref 的 Lab Resources→Policy→LiveApi 联调未执行（等统筹 ref）。
5. 权限标签仅展示映射；不改账本、不写权限。
6. 回滚：回退到 `coordination-round5-review-v1`；服务无状态，清单未应用。
