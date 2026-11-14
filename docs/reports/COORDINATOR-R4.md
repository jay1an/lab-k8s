# 第四轮统筹验收（2026-11-14，新加坡）

结论：四方成果已合到 `integration/review-round4`，统筹补齐实际往返并直接修复联调发现的问题。本机跨服务主流程与网页接口测试通过，可进入用户界面验收。**尚未部署到真实集群，也不代表官方 Coder、真实 NFS/硬配额、NAS 或 GPU 硬件已经验收。** 无需再把同一批基础接线问题交回四人各自在旧基线上重跑。

## 版本与集成

| Worker | 收到的 HEAD | 报告 |
| --- | --- | --- |
| W1 | `bdc0a4b` | W1-R4.md |
| W2 | `d37d889` | W2-R4.md |
| W3 | `0cfa5cd` | W3-R4.md |
| W4 | `de08753` | W4-R4.md |

十个提交干净导入，原始合成 HEAD 为 `b62e862`。统筹接线、加固与新增回归在 **`f7d75e7`**；原 worker 分支、main、快照与现网未改。文档标签 `coordination-round4-integrated-v1` 用于定位这一阶段，不是生产发布标签。

## 实际通过的检查

| 范围 | 本次独立复验 |
| --- | --- |
| 存储 | 执行器 37 项、原存储 55 项通过 |
| 权限服务 | Go 全模块测试含真实 PostgreSQL/schema 与 helper 子进程通过，vet 通过 |
| Runtime | Go 全模块测试及 vet 通过，新增默认 all 模式路由回归；离线 kustomize 渲染 16 对象通过，无集群请求 |
| 网页 | 契约、fixture、类型、24 项组件/单测、生产构建通过；默认跳过的 9 项接口测试另行实跑 |
| 网页真实接口 | **9 项通过**：对合成后的新 Lab API/隔离 PG、真实 LiveApi adapter 与同源代理；Coder 认证是明确 fake |
| 主模板 | 真实 Terraform 测试执行器，coder/kubernetes/external 均为 mock provider，**5 项计划测试通过** |
| 全模块往返 | 真实 Lab API/PG/helper/Runner/Runtime controller/webhook，Coder/Kube/内核配额为明确 fake，完整流程通过 |

完整往返从另一个新用户开始：真实 Cookie 会话→controller 投影并回报 NamespaceReady→公开管理员开通 Home→真实 Runner 领取/执行/回报→公开 Home Ready→官方 API 形状核实 build/参数→helper 预留并绑定→真实准入→观察与记账→controller 重启/LIST 故障→确认停止和退账。

四个具体场景：**CPU Running 后停止、CPU 仍 Pending 时停止、Basic 获批 GPU 并兑现后重复准入、停止确认后再次启动新 build**。每个场景校验旧构建身份被拒、网络故障不退账、停止后 CPU 已用＋预留回到 0。GPU 场景还校验一次 Grant 用完后当前实例的额度投影不丢失；没有调用真实显卡。

命令：

```sh
LAB_REVIEW_RUNTIME=1 sh services/lab-storage/scripts/w2-integration.sh
```

脚本仅创建并删除自己的随机测试库与私有临时目录；不使用现网数据库、kubeconfig 或特权 Socket。可重复测试在 Runtime `lifecycle_integration_test.go`，Runner 夹具在 `scripts/review/run-storage-fixture.py`。

## 统筹修复及证据

1. **W1“第二次会话失效”不是已证明的 W2 登录错误。** 脚本调用了没有登记的 integration-session，且把所有身份映射成管理员。改为独立成员/管理员、已登记凭证、正确 NamespaceStatus 的 user_id、公开 Home 的 backend 嵌套字段，并修正租约故障注入对象；完整存储流程随即通过。
2. **CPU 缺少池标签被误判。** CPU 正常复用 T4 Worker，不携带 GPU pool selector；Runtime 现在将 0 GPU 且无池标签规范为 cpu。
3. **准入的构建字段被忽略。** W3 已发送 build/reservation/revision，W2 handler 未接收。现严格核对完整身份与池、读取指定 reservation，篡改 build 在真实 webhook 往返中被拒；Premium 与标准 GPU 的计数维度分开。
4. **并发重复兑现。** 新测试实际复现同一 Pod 两次并发观察把另一个 Workspace 的预留也兑现：used=2000、reserved=0。生命周期按 subject→reservation 锁序重新读状态，重复观察只兑现一次；该回归现通过。
5. **替换 Pod 误退账。** 新测试复现旧 UID missing 在另一个 UID 仍 running 时退还同一实例占用。现在确认释放前再次检查该 reservation 的活跃对象，清扫路径同样保守；回归通过。
6. **新 build 不能提前借用旧任务额度。** 首期要求先停止并确认释放再改规格/开始不同 build；仍运行或预留中的旧实例返回 409 previous_instance_still_live。相同 build 幂等重试保留；已经失效的旧 intent 不能重放成新许可。运行中无中断换规格不在本试点交付内。
7. **有效投影。** Grant 使用次数耗尽后，当前有效实例的预算仍保留；系统 ephemeral-storage 按并发数×128Mi，独立于 Scratch。真实 GID 用于模板的 run_as_group/fs_group，不能假定等于 UID；回执也拒绝重绑 GID。
8. **默认 all 模式遗漏准入路由。** 运行时组合模式现在注册 controller 与 admission，且统一 readiness；新增命令包测试覆盖 all/admission/controller。服务地址与 NetworkPolicy 统一到 lab-policy-internal.lab-policy:8100 与 lab-runtime-system。
9. **文档/工具。** 修复迁移锁必须固定同一 PG 连接；Runtime 不再把拒绝的 observation 当 accepted；重复申请按已冻结规范返回 409＋原申请。Node 接口测试模拟浏览器的 Origin，不削弱服务端 CSRF；预览切换账号强制 live，构建显示 Review environment。测试工具不打印会话值。

Terraform 的五项计划检查分别为：新账号不依赖旧 map、使用独立 GID、stop/delete 不调用 gate、拒绝结果挡住 workload、缺身份结果拒绝（前两项在同一 run）。所有 provider 是 mock，**没有 apply Kubernetes**。

日志位于忽略的 `target/review-round4/`：`lifecycle-final.txt`、`portal-live-final.txt`、`portal-final-check.txt`、`template-tests-fixed.txt`。并发/旧 UID 的失败原始证据为 `evidence-extra-tests.txt`，修复后 Go 全模块检查通过。

## 网页验收入口

集成预览使用 **4182**，Lab API 公共/内部测试端口 18421/18422，fake Coder 18420；全部只绑定回环。构建为 dist-review，醒目标明测试环境。可真实提交与审批到隔离数据库；工作区、磁盘与显卡仍为模拟。旧 4173/4174/4180 预览未关闭。

操作与重启说明见 `docs/coordination/PORTAL-PREVIEW.md`。测试账户先经过自动化往返，可能已有已批准/撤销记录；用户可以新增申请。Cookie 切换角色会影响同一个浏览器的其他标签页，建议按一个角色一个步骤验收。

## 仍未执行与进入现场的前提

- 固定官方 coderd 的真实账号/会话/模板/provisioner 端到端仍需单独验证；本轮 Coder 是 HTTP 测试替身。现有用户名登录、账号和密码行为、IDE/预览/集群页面不能在切换时丢失。
- 需要将 helper 安装进官方 provisioner 运行包并注入受保护环境；当前只完成用户态二进制联调，未发布任何镜像。
- 候选配置需填真实镜像 digest、证书/Secret 与服务地址；特别是主机上的 Storage runner 到内部 API 的 TLS/CA 和受限网络通道仍待准备/现场确认，不能照抄示例 URL 直接上线。
- 真实 Kubernetes 准入、Lease、RBAC、NetworkPolicy 与实际调度；NFS 导出、PV/PVC、真实项目硬配额、备份恢复与现网迁移，全部待用户与统筹联合验收。未运行 server dry-run 或任何集群写。
- Scratch 继续未启用；Premium 硬件与真实 NAS 验收待条件具备。界面不把这些标成已交付。

下一步先与用户验收网页的导航、额度表达、申请/审批和存储说明，按具体意见修订；再准备官方 Coder 与现场候选的完整配置、备份、发布和回滚包。开发环境通过与现场通过分开记录。
