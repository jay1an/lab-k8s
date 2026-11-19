# R16阶段验收：已有准备，SSD功能尚未实现完整

2026-11-19（新加坡）。五份报告及当前提交已找到。W1/W2明确只交阶段1，不能按整轮功能完成验收；W5各批结论按实际范围接受。本轮无root、集群/真实库读写、新下载或部署。统筹尝试两台compute免密SSH均被拒，没有改用密码或提权。

| worker/ref | 已有交付 | 实际剩余 |
| --- | --- | --- |
| W1 d34d95c | 只读probe、后端输入样例、边界说明 | SSD登记/硬限额/扩容执行、NAS备份模块、任务客户端全未实现 |
| W2 fc886f0 /32da9ff | 旧external修复1d15486通过；SSD公开契约、Scratch正数拒绝 | SSD migrations/API/容量承诺/任务claim-report/调度/内部挂载字段均未实现；公开样例active_task=null不符合自身schema |
| W3 c5be8c8 | SSD最终身份/claim准入规则及本机正负例；Scratch guard | 模板/work和desired-state接线未做；合法Pod身份继承被误拒，消费者目标失败 |
| W4 db81f75 /24ccf49 | SSD/同步/管理员页面、PortalApi方法；Scratch入口移除 | 首次立即同步被禁用；真实API/轮询/失败/切账号未验，页面还假定任务开始即有快照 |
| W5 W5-R16两批 | 旧external新旧对照、准入负例、原前端与契约语法检查 | 端到端全未测属实；新增3目标需补，契约要验实例符合schema而非只YAML可解析 |

## 旧库存问题关闭

已读 `target-r15l/w5/logs/r16-r15s-external-1d15486.log`：成功external=1/available=1。源码同事务应用externalIn并写回，W5还验旧快照拒绝before=after=1及原7目标、冻结HTTP；接受这一修复，不再重开旧GPU矩阵。代码结果不等于现网GPU开放。

## 新增三个目标复现

1. **W3继承误拒**：`TestCoordinatorR16SSDInheritsRegisteredPodIdentity`，Pod已有可信runAsUser/GID/NonRoot，container只省略这三项且保留其它安全约束，当前返回3条身份违规；原3个SSD目标仍过。实际模板也在Pod级设置UID/GID，不能把“每容器必须重复字段”当真实身份。应比较继承及容器覆盖后的有效值，同时保持恶意覆盖拒绝。[官方继承/覆盖语义](https://kubernetes.io/docs/tasks/configure-pod-container/security-context/#set-the-security-context-for-a-container)。fixture：[身份](../../scripts/review/fixtures/r16-inherited-identity_test.go.txt)。
2. **W4首次同步不可点**：当空间Ready、active_task=null时，`立即同步`被disabled。当前条件包含`!sync.active_task`，导致首次任务没法创建；实际React目标原展示1过、新交互1失败，typecheck通过。fixture：[按钮](../../scripts/review/fixtures/r16-first-sync.test.tsx.txt)。排队/运行禁止重复是对的，空闲应允许提交。
3. **W2公开契约nullable矛盾**：JSON示例sync_settings.active_task=null，但SSDSyncSettings schema只引用object，不允许null；Draft202012实际验证1失败（None is not of type object），其余3示例过。复现：`python3 scripts/review/r16-contract-examples.py --contracts-root /home/jay1an/coder/worktrees/w2-round6-auth-evidence/contracts`。先校准无空间/无任务/未知值与required字段的实际DTO语义，再补后端。

W4还有两项源码可见限制：活动任务轮询2分钟后静默停止；文案声称“任务开始时的快照”，但W1没有快照执行器，当前契约无一致性模式。继续时应如实处理长任务/手动刷新和真实snapshot或live_file_copy，不在原型中许诺未实现的快照一致性。未把这些当额外端到端实测失败。

## 不能再把哪些项目当等待条件

两compute的设备/余量/quota/NFS/网络事实确需联合盘点，但**不妨碍W1写可配置执行器与非root临时文件/fake受保护适配器测试**。同样W2可在独立PG完成真实API与任务，无需先等宿主安装。小契约只是交接点，不是整轮完成；W2还需补内部协议让W1/W3并行，公开/me/ssd并不能代替internal claim/report和helper。

## 只读现场事实输入（用户随后已回传）

用户已执行以下只读盘点并回传两份JSON，探针固定副本来自d34d95c。[实际事实与系统盘保护](../coordination/SSD-COMPUTE-FACTS-R16.md)：01/02可用1669.91/869.22GiB，均/data独立ext4、eno1千兆，quota/NFS unknown；用户明确只用/data SSD，另一块盘保留系统。该输出非分配预算，不据此部署/标Ready。以下为已执行方法，无需重复索取：

```bash
ssd_probe=/home/jay1an/coder/development/target/review-r16/compute-probe.py
for ssd_host in 10.0.0.213 10.0.0.110; do
  ssh "jay1an@$ssd_host" 'NODE_ROLE=compute python3 -' < "$ssd_probe" || break
done
```

输出只用于对应compute，不能把control已有prjquota当其能力；未知仍未知，不因此启用硬配额或NFS。

## 续接

[R16F提示词与依赖](../coordination/workers/ROUND16F-SSD-CONTINUE.md)：原五人可同时收到续接任务；W1/W2完成执行/业务实现，W2先内部小契约；W3先继承小修、接线等此契约，W4先按钮/文案/交互目标，W5分ref验。无需新worker，不改用户现有workspace/Home，不提前部署或让用户sudo安装半成品。
