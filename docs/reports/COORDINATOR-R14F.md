# R14F：W2/W3通过，W1仅余删除前保护；控制服务包已准备

后续更新：本计划已部分执行，Policy/Portal上线；真实Runtime与UID恢复的新缺口见 [R14H现场报告](COORDINATOR-R14H.md)。下文是准备时的验收快照。

2026-11-18，新加坡时间。**尚未执行本轮镜像导入、真实候选库迁移或集群部署。线上仍是 R13F；Home 尚未 READY。**

## 修订验收

| 交付 | 中央结果 | 后续 |
| --- | --- | --- |
| W1 21db023 → 988249e | 原48项通过，含 completed resize 重放、删claim后重建失败恢复、外来owner拒绝 | 只补下述删除前保护 |
| W2 d517164/d4913f8 → 7ab1dd3/006b640 | 独立随机库3项目标测试通过、0skip，测试库已明确DROP | 本轮关闭 |
| W3 16e3bec → 21c2102 | 实际HTTP JSON→client→controller→Quota回归通过；controller/policy/project测试通过 | 本轮关闭 |
| W4已通过的R14界面 | 保留此前类型/9项目标检查/生产构建结果，不重复返工 | 与新Policy一起上线 |

W2升级用与线上一致的旧 PROVISIONING/pending 形状验证：目标100Gi保留，未确认实际上限清空，原任务ID和预算保留；已确认Home/resize不被清空。证据 `target/review-r14f/policy-results.json`。不重跑149项旧矩阵。

W3真实wire路径已带 `home_storage_bytes`，不再投影PVC=0/storage=0；实际镜像/两owner/内部地址/TLS进入渲染产物。已通过的publisher及前端不重派。

## W1尚余3个实际失败

在原中央回归文件追加三个真实状态机负例（FakeKube/FakeQuota，无root/live I/O）：

- PV reclaimPolicy被改为Delete，resize仍成功；删除这种PV可能触发底层数据删除。
- PVC.spec.volumeName指向另一个卷，仍接受维护。
- CSI server变为外来地址但handle保留原值，仍接受维护。

三项均应在改硬限额/删对象之前拒绝并保持原对象；当前未拒绝。原3项恢复回归依旧通过，新3项失败，`target/review-r14f/delete-guards.log`。完整可信源还需检查driver/server/share/handle及claimRef/UID，不能仅修三个字符串。

仅交原W1 [R14G删除保护](../coordination/workers/R14G-W1-delete-guards.md)，不新开worker、不重写已过状态机、不让W2/W3重做。它阻止启用真实存储resize，不阻止先部署已通过的控制服务。

## 已准备的实际控制服务包

私有目录 `/home/jay1an/coder/development/target/prepare-control-r14f`，源码21c2102：

- 新Policy/Runtime静态amd64二进制，复用已验R10镜像层离线生成两个OCI；没有重新下载workspace镜像/provider。
- Policy镜像 `localhost/lab-policy@sha256:15e971fdee9070f7e4607167d8e940adafe8c13579f465e78ea159bca99a8645`。
- Runtime镜像 `localhost/lab-runtime@sha256:049db9140a2dd86fd504f47e96d4a6e9a56a9c89ff2883e8c9adc93ce2c03b1b`。
- Runtime13个基础对象，单副本固定control-01，仅两真实owner；无Webhook/VAP、无存储执行器对象。私有Runtime token只复制到对应Secret，不输出值。
- Runtime新leaf由现有候选CA签发，3个服务DNS验证通过；根签发私钥不进入包/Secret。后续准入与Coder公开CA继续使用同一CA，无需Mac重新信任。
- Policy仅改镜像，Portal仅切换静态ConfigMap，保留原identity单文件、Nginx、网关和账号。
- 执行器先备份Policy候选库并核验自定义dump目录，再更新Policy/Runtime；必须看到真实namespace_ready及PVC=1、精确Home storage字节后才切换Portal。失败保留证据，不将Home写成READY。

`deploy/coder-candidate/platform/r14/control_ops.py` 默认只读；镜像/架构/执行范围/现有对象身份/同CA/门户identity预检通过。新增操作保护5项通过：凭据只走stdin且shell清理trap保留、未验证备份阻断、未导入镜像阻断、错误OCI manifest阻断、容量精确比较。没有例行全包SHA或重复旧认证矩阵。

主机步骤只导入两个镜像，需要用户终端sudo；已给出具体命令。收到成功后统筹继续此前用户要求的真实Home链部署。先用真实Runtime消除NamespaceReady前置，W1修好后再安装存储链/创建实际Home；后续限定准入、CPU模板及工作区生命周期单列验收。当前不宣称其已完成。

## 保留与回退

保留两账号UUID、24CPU/64GiB/3工作区/100GiB预算、旧pending任务及所有文件/旧PV/PVC。回退只恢复保存的Policy镜像/Portal volume并停新Runtime，保留加法迁移列与新Namespace；不自动删卷/删目录/还原整库。具体步骤见包内README。
