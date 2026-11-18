# R15H：官方模板导入通过，真实 CPU 创建定位到两条冗余调度条件

2026-11-18，新加坡时间。收到原 W3 R15G 后，统筹合入 `7818fc0→a852fab`，只改模板和测试，未重新构建/导入 Runtime。

## 验收通过

- 独立离线 Terraform 13/13；新增真实导入上下文和带 state 的目标检查通过，未重复旧矩阵。
- 新独立浏览器上下文使用正式 CA 完成成员 OIDC；临时维护会话仅在同版官方 Coder 回环实例用于模板管理，公开 OIDC-only/成员角色/服务只读凭据保持。
- 候选官方 publisher 导入、建模板、成员修改拒绝与读回全部成功：模板 `68050cc3-94a0-4f31-95ba-8cefacb957fd`、活动版本 `d5cd57fe-e980-41a0-90db-9aa8a391668b`，缓存 CPU VS Code image，2 vCPU/4GiB/0 GPU，个人 Home 来自可信 gate，无手抄 UID。
- `free-gate` 模式仍为组织可见、Policy gate 实际授权，不声称有企业模板 ACL。写前备份并复核 Policy 备份目录后，统筹只创建 CPU pool 和实际模板→pool 映射，没重放种子或改预算，没有开放 GPU。
- 正式成员自身 API 创建工作区 `0c89798c-8e90-4932-9f8a-4203ec5a7ab3`，build `45cc4280-094a-4083-b232-6a6c289f173d`：真实 helper→官方身份/参数读回→Policy 授权→原子预留2000m/4GiB/1workspace→可信 binding 均成功。

## 尚未通过：Deployment 创建

当前模板 required affinity 带两条 `node-role.kubernetes.io/control-plane/master DoesNotExist`，Go `static.go` 对这两个 key 一概拒绝，误把“排除控制节点”判为“选择控制节点”。因此 Terraform apply failed，只有短暂 Service 创建成功；没有 Deployment/ReplicaSet/Pod，没有虚报 Running/Agent/IDE 或用户文件读写。

用同一真实 binding/预留做了两份 server dry-run，均为实际 provisioner SA：

| 同一工作区/额度的调度条件 | 实际结果 |
| --- | --- |
| hostname In 两计算节点 + 两条 DoesNotExist + compute role | webhook SECURITY_RULE 拒绝 |
| hostname In 两计算节点 + compute role，去掉两条重复排除 | 通过，created (server dry run) |

这只证明兼容调整在现有准入下可行，没有把诊断对象 apply。首选原 W3 仅删冗余模板表达式并补生产者/消费者检查，保持 compute/amd64/hostname白名单和所有现有安全规则，不为此要求用户再次导入控制服务镜像。

## 清理与保留

- 失败工作区经正式成员 API stop job succeeded，再 delete job succeeded；GET workspace410。临时 Service 已删除，两试点 Namespace 无工作区 Pod/Deployment。
- CPU pool 暂停并显示“试点暂停：正在修复模板调度兼容问题”，其他pool未创建/开放；已发布模板保留，下一次可用新受控版本更新现有模板，不重复建用户/库/Home。
- 此次无 Pod 曾被观察，未伪造缺失 UID 或直接改账本。**实际发现第二处缺口：未产生 Pod 的失败构建无法自动退账。** 初始曾按 expires_at 认为10分钟TTL会清理，实际等待超过12:07:35Z后仍为 RESERVED；复查实际 `ExpireReservations` 只处理已有 Pod observation 的 missing/failed，Runtime 对从未观察到UID的实例直接跳过，没有对应释放证据。因此先前“自动退回”的判断不成立，已在用户进度中更正。当前仍预留2000m/4GiB/1workspace，used均0，预算上限不变。已停止仅观察的等待脚本，不能写成已归零。
- 最终再次逐项核对14PV/14PVC的UID/spec/Bound、两Home行与原预算均保留，两个Namespace工作负载/Service为0；三个存储unit active，候选控制服务1/1。成员临时会话已官方logout并删token文件，维护会话/进程已回收，NFS/网关保持。真实挂载、运行中停止/删除保文件、终端/IDE仍待合法 Pod 启动后执行。

私有现场目录 `target/prepare-cpu-r15g`；worker仅消费明确列出的脱敏 evidence。原 W3 [R15H 调度小修](../coordination/workers/R15H-W3-cpu-affinity.md)和原 W2 [无 Pod 失败退账](../coordination/workers/R15H-W2-never-created-release.md)可同步发送，无新worker。W3调度修改立即做；无Pod观察/释放接线先等W2小份可执行契约，不等其GPU模块全做完。W1/W4现有任务继续，不新增任务或重发。W3导入任务已通过，不再重做。

下一次现场应先验证该现有模板的活动版本仍为上列值，再用受控管理会话上传修订 tar，创建关联该 `template_id` 的新 version，导入成功后通过官方 `PATCH /api/v2/templates/{id}/versions` 的 `{id: new_version_id}` 切换活动版本并读回；该接口已从本机固定版本官方 SDK核对。不要原样重跑只会创建同名新模板的旧 `publish.py`。模板/准入目标检查通过后才重新打开 CPU pool、取得新成员会话并新建试验工作区；不要继续读取已删除工作区的旧 `workspace-created.json` 作为新构建。
