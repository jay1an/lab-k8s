# R15M：CPU真实生命周期、Home持久化与权限验收

2026-11-19（新加坡时间）。已读W2/W3/W5 R15M报告；本轮不仅审报告，还完成已授权的两控制服务更新和真实CPU试验。

## 结论

| 范围 | 结果 |
| --- | --- |
| 旧无Pod预留退账 | 两条通过正常never_created证据链释放，4CPU/8GiB/2ws归零，无SQL改账 |
| 真实CPU工作区 | 官方成员创建，Pod在lab-t4-02 Running/Ready，账本USED2000m/4GiB/1ws |
| 个人Home | 容器UID10001实际NFS写入；停止再启动文件保留；删除工作区再创建另一工作区，文件仍保留 |
| 停止/删除释放 | 官方API job succeeded；对象消失后used/reserved均零，删除后GET410 |
| 配额与角色 | 32CPU请求相对24CPU预算被Policy QUOTA_EXCEEDED拒绝，未产生reservation；成员admin/users403，管理员同路由200 |
| Agent/终端/IDE | **未通过**。工作区内候选域名无法解析，Agent下载重试，Agent connecting；官方Coder SSH40秒等待超时 |
| GPU | **仍不开放**。最后一卡并发预留修订已通过，但能力再校验、可信容量刷新和实际调度消费者未完成 |

所有本轮试验workspace均正常删除；两个namespace无工作负载/Service，CPU新建已暂停并显示Agent网络待修原因，GPU维持关闭。保留测试Home中专用 `.lab-pilot-r15m/proof.txt` 供后续终端验收，不删除原文件。

## 合流、构建与控制服务更新

- W3 `e9c346e→47377d1`：可信LAB_WORKSPACE_ID、CronJob嵌套标签/冲突识别与诊断。
- W5安全边界QA `d6cfd94→9272516`。CPU产品冻结 `92725169c4904f150c02a1f74eef4846eee10e7a`。W2 GPU f8b4a53/180e8bc不合CPU。
- 统筹定点回归通过：Runtime CronJob及W5边界/默认容忍项；实际新Policy二进制→实际Runtime HTTP→随机PG联合5/5；官方协议4/4；Terraform离线init/fmt与import五项通过。随机库均DROP，不重复旧认证矩阵或整包SHA。
- 两个静态amd64二进制沿用已验收R10基础OCI，离线替换单个binary层，没有下载新包。包 `target/prepare-control-r15m`；真实两Deployment image patch server dry-run和四个范围拒绝检查通过。
- 用户终端完成导入2镜像；统筹普通权限备份Policy并核对custom dump目录、迁移7→9，然后仅更新必要控制服务。

| 服务 | 现场镜像 |
| --- | --- |
| Policy | `localhost/lab-policy@sha256:7c9bffc1730056d9be336146a69e3795ae1d294205676c7b8ecee384766d57c1` |
| Runtime | `localhost/lab-runtime@sha256:bb8c54c4dd42bd0d32a6786694bca14372cf54829a26c1509762693c65174eca` |

现场首次保留数据对比发现：旧一次性LAB_POLICY_BOOTSTRAP_ADMIN配置让新进程重启时把已有管理员username改为bootstrap-admin。统筹先验证原platform_admins行仍存在，再只退役该一次性env引用；通过正常管理员OIDC与Lab /me恢复原用户名，无SQL改profile。修正后数据保留比对通过；不重置账号或角色，bootstrap Secret保留。源码操作器允许并明确记录这项退役，不掩盖首次中止。

两个旧预留：286ccd62-9395-453d-99bc-34bf0a69f6b7、5fe90d97-b41c-49dc-8ae8-829270711090，最终state=RELEASED、reason=never_created。先前摘要第二条ID有误，以本次真实账本为准。

## 真实CPU证据

沿用模板 `68050cc3-94a0-4f31-95ba-8cefacb957fd`；官方导入与发布 `cpu-r15m-1`，活动版本 `41da586f-f337-41bc-9577-5a43c2f6e31e`，只增加可信workspace ID，仍用已缓存CPU镜像8b4e536d…，不冒充新r15k工具镜像已接入。

第一个workspace `6616466c-be45-453b-ad63-5c2ca1ef83d5`：

- start `20ccce2c-45e7-4c06-bad7-480c3ca86e58` succeeded，Pod位于lab-t4-02、UID10001；Home写入与LAB_WORKSPACE_ID真实值验证。
- stop `45684cf8-59c1-47b8-81e2-6530eca6afdc` succeeded；正常对象观察释放、账本0。
- restart `937defd4-a27c-44ed-9cc6-41a8f1af904e` succeeded；新Pod回读原文件。
- delete `f894b485-8187-4634-9bfa-51d6f7e0f3ec` succeeded，GET410；对象与占用清零。

第二个workspace `36dfed96-f514-438f-8608-81a0fd367561` 验证删除后共享个人Home仍在；回读原文件成功后，delete `dab3d1b3-c96b-41ba-ad92-bf35b14345b2` succeeded、GET410，全部释放。另一个32CPU拒绝用例也已删除，无reservation。

Home检查通过受控kubectl exec进入**已有普通用户容器**，没有提权/新特权Pod/访问宿主文件；不能将其写成Coder SSH或网页终端成功。实际Agent启动日志明确 `curl: (6) Could not resolve host: coder-candidate.lab.internal`。NetworkPolicy对公开HTTPS出口也需一起核对；只加hosts不保证全链路。

最终保留检查：subjects/budgets/homes/platform_admins整行（忽略更新时间）保持；14PV+14PVC UID/spec/Bound均保持；两Home配置100GiB保持，未改内核限额或NFS导出；三存储unit active。两普通OIDC测试会话已官方logout并复核旧会话401，token文件移除；私有维护会话及进程已回收。旧退役控制器未重新启动，网关/CA/原文件未改。

## GPU独立复核

W2 180e8bc与其最新76708ab的Policy产品源码一致。统筹将W5 f8f849d实际HTTP并发准入用例应用到自己的临时源码：200/409，活跃reservation1、available0；W2库存两个目标也通过，不能再把旧f8b4a53失败写成当前修订未修。

新增失败反例：合法同type授权后，实际admit时type的whole_card=false、tier改premium（原standard pool）、mixed_card_node=true，三例仍Allow。事务内只检查known/schedulable/available，遗漏能力再验证。另有实际内部selector响应、容量刷新、显存JSON字段待接；GPU继续留分支，不污染已上线CPU。

## 后续与证据

[R15N提示词及发送依赖](../coordination/workers/ROUND15N.md)：原W2/W3/W5同步；W3先修CPU Agent网络，不等GPU，GPU接线等W2可执行内部约束；W5按各具体ref增量复测。不新增worker，W1/W4不返工。

- 更新包：`target/prepare-control-r15m/evidence/`（backup-verified、activated、bootstrap-retired、runtime-ready、联合测试与操作检查）。
- 真实生命周期：`target/prepare-cpu-r15m/evidence/`（template-updated、home-write、first-stop-release、restart-home、final-delete、home-after-delete、quota-denial、preservation-final、sessions-cleaned）。
- GPU：`target/review-r15m-gpu/{w5-latest,w2-inventory,admit-constraints}.log`；新失败fixture版本化于 `scripts/review/fixtures/r15m-gpu-constraints_test.go.txt`。

未执行真实GPU、Agent成功连接/终端/IDE、W1新工具镜像节点导入、真实容量刷新或NAS迁移；没有声称整个平台已完成。
