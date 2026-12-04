# R36 逐卡 GPU 归属与 CPU 入口

中央基线 `8eeaacc`。现场两台计算节点 `lab-t4-01`、`lab-t4-02` 共 4 张 Tesla T4。R35H 已实测单卡 CUDA 与额度 4→3→4。临时 GPU 池、试点模板、试点工作区和授权已清理。真实成员视图只有 `lab-cpu-small`。本轮交付只读逐卡归属、GPU 等级显示和 CPU 创建入口。正式 GPU 模板的开放对象与配额由后续发布决策确定。

W1、W2、W4 可并行按下列契约使用合成数据。W4 的 CPU 入口可独立验收。W5 等三份提交后联验，统筹负责合入、现场发布和单卡实测。Worker 仅在工作树和隔离环境操作，节点安装与主机权限操作由用户和统筹执行。

## 跨服务契约

- 节点 PodResources 提供节点、Pod namespace/name、容器和设备 ID 的当前采样。以 NVIDIA GPU UUID 与同一节点硬件清单匹配。对当前 Pod 的节点、生命周期和创建时间做校验，绑定 Kubernetes 实际 Pod UID；无法确认是同一实例时保留 `unknown`。现有 `gpu_pods` 账本去重证据及字段语义保持独立。
- Resources 受保护的快照可选增加节点字段 `gpu_assignment`，含 `observed_at`、`status`（`fresh`、`stale`、`unknown`）和 `items`。每项含 `gpu_uuid`、`allocation`（`allocated`、`unallocated`、`unknown`）、可选 `pod`（`namespace`、`name`、`uid`、`container`）。同一 UUID 重复、一张卡存在多组归属、无法解释节点已有 GPU 请求、来源缺失或过期时，相关设备保留 `unknown`。`unallocated` 需要本轮完整可信的已分配及可分配设备观测。利用率独立显示。
- Policy 公共响应保留逐卡 `allocation`。新增可选 `workspace_name`，仅对工作区本人或 Lab 管理员展示，归属需按可信 workspace/build 绑定确认。非本人的卡只显示占用状态。公共响应始终去掉原始 `gpu_assignment`、`gpu_pods`、Pod UID、命名空间和容器名。旧快照兼容。
- 现有 `permission_label` 由 Policy GPU 型号目录的 `tier` 生成显示值 `标准` 或 `高性能`，界面改叫“GPU 等级”。当前 `tesla-t4-16gb` 已登记为 `standard`。类型未登记或证据不足显示“未分类”，等级字段只用于展示，继续采用正式型号、额度、Grant 和准入规则授权。

## W1 · 节点采集和 Resources 私有证据

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage`。按中央 `8eeaacc` 重用 `services/lab-resources/collector/`、Resources 快照及 `deploy/lab-resources/`，只改这一链路。先实现隔离的 kubelet PodResources `List` 及 `GetAllocatableResources` 读取，核对 NVIDIA 插件的实际设备 ID 策略。真实 API 走本地 Unix socket；提交仅专用节点组件可读该 socket 的发布清单和验收步骤，用户工作区与现有监控权限维持原范围。采样实行超时、有限重试和既有频率，输出只包含必要 GPU 数据。PodResources 无有效返回时，已有型号、显存和利用率采集继续可用。

测试一张正在分配但利用率为 0 的卡、释放后空闲、读失败、过期、Pod 名称复用、UUID 重复及未识别设备。交付提交号、局部测试命令和发布所需节点权限。限定两台 T4，沿用现有镜像缓存规则。

统筹已核实两台计算节点的 NVIDIA 插件报告 `deviceIDStrategy=uuid`，并准备好 `k8s.io/kubelet v0.36.6` 与依赖缓存。开发期测试使用本地临时 Unix socket，节点真实 socket 与 GPU UUID 对照留到联合验收。共享开发主机有 Go 1.26.10，默认 PATH 未包含它。下面命令已从 W1 工作树离线实测通过；`smoke/` 内的 `go.mod`、`go.sum` 和 `socket_test.go` 可作为依赖及模拟服务参考。

```bash
env GOPROXY=off GOTOOLCHAIN=local /home/jay1an/coder/tools/go/bin/go \
  -C /home/jay1an/coder/development/target/r36-w1-podresources/smoke \
  test -mod=readonly -count=1 -v .
```

### W1 第二次验收修订

继续 W1 原工作树，从 `68b6232` 修复两项已复现问题。

1. `readPodResources` 只填 namespace/name/container。当前主循环单独查询 Pod 后，传入 `buildAssignment` 的设备引用仍缺少 UID，因此通过 API 核验的 0% 利用率卡也显示 `unknown`。接通实际采集入口，核对 Pod 绑定的节点、当前容器及实例生命周期。补覆盖同名重建、跨节点及身份不明的负例；正常换 Pod 领同一张卡后应能确认新归属。保留 `gpu_pods` 额度证据。
2. 实际 API 的 Pod `--dry-run=server` 返回 `violates PodSecurity "baseline:latest": hostPath volumes (volume "pod-resources")`。提供适用于现有集群的专用采集接入方案，保留现有租户和遥测命名空间的准入策略。宿主节点读取方式、所需权限和失败时的降级写清。当前两台计算节点的 socket 权限尚未证实，安装及权限验证留给联合验收。Worker 仅做离线检查，保留当前采集器的运行和回退路径。

复测入口为 `/home/jay1an/coder/development/target/review-r36-coordinator/collector-overlay.json`。在 W1 的 `services/lab-resources` 目录，用上述 Go 环境运行 `go test -mod=readonly -count=1 -overlay=/home/jay1an/coder/development/target/review-r36-coordinator/collector-overlay.json ./collector -run TestReviewR36SocketToAllocatedCard`。测试使用临时 gRPC socket 和模拟 Pod API。提交修订、最小复测证据及现场预检步骤，W5 等该提交。

### W1 R36F 复验

继续原工作树 `a8162d6`。模块测试、0% 利用率已分配卡的独立正例、两个新版 Pod 的服务端 dry-run 均通过。待修两项：

- 两个 Deployment 引用 `gpu-podresources-lab-t4-01/02`，生成的 PVC 为 `gpu-podresources-t4-01/02`。加短检验覆盖 Pod→同 namespace PVC→PV→节点、只读挂载及独占绑定。收口现场切换说明，旧 DaemonSet 与新 Deployment 不同时写同节点样本，fallback 的还原也避免双写。
- Node 与容器正确时，若 API 返回的同名 Pod 在本次 kubelet 设备采样后才创建，当前用 `CreatedAt <= now` 会把该次分配标到新 UID。用实际采集时点验证身份有效期，该情况保留 `unknown`，后续可信的新样本可以正确展示。合流联验以中央 `8dc808c` 上现有逐设备 JSON `uuid` 与内部 `gpu_pods` 为基础，保留两者。

证据目录 `/home/jay1an/coder/development/target/review-r36-coordinator/`。Pod 准入和缺失引用见 `collector-r36f-admission.json`。在 W1 模块使用上述离线 Go 环境执行 `go test -mod=readonly -count=1 -overlay=/home/jay1an/coder/development/target/review-r36-coordinator/collector-r36f-overlay.json ./collector -run TestReviewR36`。对应日志为 `collector-r36f-chain.log`。本机验证即可，实际 socket 权限留到现场。

## W2 · 成员可见归属与等级

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，基线 `8eeaacc`。在 `services/lab-policy` 实现可选内部证据的严格解码、工作区归属核对和公共视图裁剪，复用现有只读 Coder 身份与 GPU 型号目录。先用上述契约构造合成响应，与 W1 对齐实际字段后复跑。根据硬件型号和已登记的可见/标称显存匹配 GPU 类型，沿用现有 `permission_label` 生成等级；禁止从节点角色或卡号猜等级。

测试本人、另一成员和 Lab 管理员三种会话。同一张卡应给所有成员正确分配状态，名称仅授权会话可见。断言原始证据全部留在内部，带证据和旧快照均返回 200，已有额度 4→3→4 用例继续通过。交付提交号和目标测试命令。

## W4 · 资源页及 CPU 创建入口

沿用 `/home/jay1an/coder/worktrees/w4-round6-joint`，基线 `8eeaacc`。只改 `web/lab-portal/`。CPU 池卡片文案使用“额度内直接创建 · 无需审批”，面向成员的按钮使用“创建工作区”，跳转已验证的 Coder CPU 创建入口或现有模板选择入口，保留额度不足时的说明。GPU 申请审批仍走现有入口。

资源页显示逐卡分配状态与已获授权的工作区名称。把“权限标签”改为“GPU 等级”，缺类型显示“未分类”。缺采样显示“未知”，去掉永久性的“尚未接入”文案。以 mock 先测 CPU 点击路径，再和 W2 合并证据。交付提交号和前端目标用例。

## W5 · 联合验收

W1 `01f3e88`、W2 `9adc004`、W4 `6658eae` 已合流。以统筹提供的中央合流提交为基线，在 W5 原工作树和隔离环境执行。用采集器实际产生的 JSON 经 Resources→Policy→门户联验，不为任一层手工补字段。覆盖分配、0% 仍占用、释放恢复、采样过期或当前 Pod 身份无法核验时为未知、本人和管理员可见名称、其他成员隐去名称。确认公开 API 无 Pod 原始字段，R35H 额度用例仍为 4→3→4，CPU 额度内入口可达。

证据目录 `/home/jay1an/coder/development/target/review-r36-coordinator/` 中已有 `collector-r36g-admission.json`、`collector-r36g-central.log`、`policy-r36-central.log`。采集端和各层定向测试已做，优先补跨层链路。发布清单只做离线核对；实际绑定、socket 连接和一张 T4 的 Pod 内 UUID、采集记录、成员页面三方对照由统筹在现场完成。交付 `docs/reports/W5-R36.md`，记录命令、结果和未覆盖项。

## W1 · 现场 socket 权限收口

真实节点 `lab-t4-01`（`.210`）、`lab-t4-02`（`.211`）均为目录 `750 0:0`，socket `755 0:0`。专用采集器 UID/GID `65532:65532`，当前附加组 `0`，能够遍历绑定目录但没有连接 Linux Unix socket 所需的写权限。中央 `d7b271d` 已通过隔离跨层验收。

从 W1 原工作树 `01f3e88` 继续，交付最小宿主机权限包。使用试点专用非零附加 GID，只在 `/var/lib/kubelet/pod-resources` 和其 `kubelet.sock` 加对应访问 ACL，保持原 root 属主、其他 ACL 和采集器 PVC 只读。清单使用同一 GID，去掉采集器附加组 `0`。现场预检先验证 GID、目录和 socket 类型、所有者及 ACL 支持；只读预检通过后才允许执行。以 65532 身份从未授权到授权再到撤销三阶段验证连接，失败原样回滚。明确 kubelet 重建 socket 后旧 ACL 不随之迁移，试点窗口停止并复查；长期启用前另验恢复路径。提供离线测试和命令，不执行真实节点写入、提权或 kubelet 重启。

`688d36a` 复验修订。模拟测试通过；独立实证中命名 ACL 未识别、普通文件被报告成 socket、socket 缺失仍可报告就绪、第二次修改失败时目录 ACL 残留、`setpriv` 组合参数被系统拒绝。保留 GID 63001 方案，提交仅一次性试点的预检/授权/撤销。使用数字 ACL 输出并验证 mask 后的有效权限，检查实际 inode 类型、固定 GID/组名以及旧 ACL 冲突。撤销及半途失败恢复原 ACL 和有效权限；用测试覆盖 socket 重建后的检查。`PathExists` 会在 oneshot 结束后重新触发，本轮省去 systemd 安装和自动监听。把实际失败场景加入针对性测试即可，跨层联验已通过。

`bce3fb9` 复验。3 项原测试及 shell 语法通过，一次性模式、真实类型判断及 `setpriv` 参数已修正。证据 `target/review-r36-coordinator/acl-r36i-review.log`。继续限定试点原始模式与两个固定路径，修复三点后再交现场：

- 授权输入固定为 `lab-gpu-collector`/63001，组号或名称冲突时预检失败。当前预检接受 GID 0。
- `getfacl -n -p` 的 `group:63001:rwx #effective:r-x` 应识别为有效 `r-x`，当前返回缺失。区分条目存在和 mask 后权限；试点可对非预期的旧扩展 ACL 直接拒绝，避免扩大其他主体的有效权限。
- `revoke` 应在 socket 消失或换 inode 时仍恢复原目录 ACL，保护新 socket；当前整步拒绝且目录未清理。授权成功应保存本次原 ACL 与 inode 供撤销使用。删除单个组条目不能证明原 mask 已恢复。半途回滚即使一处失败也继续尝试另一处并逐项报告。补测第二步失败、原样恢复、socket 重建及再次执行。

`417a1fe` 复验。原三项定向用例通过。独立用例 `target/review-r36-coordinator/acl-r36j-review.log` 复现三个剩余问题：第二次 `apply` 覆盖授权前原 ACL；保存状态失败后授权未撤销且无回滚记录；更换后的 socket 上已有的 `g:63001` 被误删。对本次窗口使用以下验收：

- 首次修改任何 ACL 前，独占保存授权前原 ACL、对象身份和固定组。若已有状态，第二次 `apply` 可明确拒绝，也可确认是同一授权后原样返回；都必须保持第一次状态文件不变。状态写入失败时不应产生任何授权。
- `revoke` 恢复同一目录和同一 socket，保持原 ACL；旧 socket 消失或替换时，只恢复原目录，新 socket 任意 ACL 全部留存。用精确 ACL 快照比对，避免把新 inode 的 `63001` 条目当成本次创建。
- 固定同时检查组名和组号。验收仅补上述实际路径，继续无 systemd、无节点修改。

四个本地镜像的实际发布引用已带入试点预检。两个节点的 8 个采集对象以及控制端 3 个更新全部通过 API 服务端 dry-run；证据 `target/prepare-r36-pilot/preflight.json`。权限脚本通过后复用，无需重构建。

`db83b37` 复验。原五项通过。独立注入仅第二次 `save_state`（写授权后 socket 身份）抛出 `OSError`，两处 ACL 已修改，后续撤销会保留仍获授权的 socket 并删备份。将该异常纳入现有双路径回滚后，隔离副本通过新增用例和原五项。W1 复现命令 `python3 /home/jay1an/coder/development/target/review-r36-coordinator/acl-r36k-review.py /home/jay1an/coder/worktrees/w1-platform-storage/deploy/lab-resources/podresources-acl`。只需修正授权后状态写失败路径，清理备份前确认两处已恢复。证据 `acl-r36k-worker.log` 和 `acl-r36k-preview.log`。

`7879699` 通过统筹复验并合流。权限包六项、独立的第二次状态保存失败回归通过。现场先执行 `target/prepare-r36-pilot/tools/r36-node-preflight.py`，核对两计算节点的 ACL 工具、既有 ACL、专用组及残留状态。实际 ACL 授权、镜像导入、单卡试点由联合窗口执行。
