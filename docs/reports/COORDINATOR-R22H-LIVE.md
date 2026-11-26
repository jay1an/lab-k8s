# R22H 已发布，真实 init 成功但重复 apply 阻断完成回报

2026-11-26。用户确认终端导入完成，包内 imported=true/count=1；统筹已按已有完整 R22F 授权发布 Runtime 镜像 `6a57ebe…`。Deployment rollout 完成，新 Pod `lab-runtime-c78596999-qjh29` Ready，默认时钟崩溃已消除。四 owner、POD_NAME、八份 PVC 与门户配置保持。未改账号、配额、NAS、网关或任务账本。

## 真实初始化结果

r22a init Pod `home-init-0a985f29705f46bbbf6dcaf0e8915d62-b04c4a00`，UID `2595eb2e-e0d1-49ab-afc7-dfde5c7ecedd`，lab-t4-02 上于 2026-11-26T05:07:43Z **Succeeded / exitCode=0**。实际容器 UID/GID31011，100m/128Mi，当前本人 PVC，说明受控写入/删除 probe 及数值属主检查已成功。原始对象保存在 Home bundle 的 evidence/r22h-init-<uid>.json。

但 Home 尚未 READY。下一轮 `ensureHomeInit` 先重复 apply，Kubernetes UPDATE 合并保留 scheduler 写入的 nodeName，被原有准入“Home init may not use host namespaces or a fixed node”403拒绝，无法进入后续 GET/成功上报。两 Home 仍 PROVISIONING，未创建 CPU 工作区、未执行真实用户手动备份。

以 Runtime SA、移除提交 body 的 nodeName，对同一 Pod 真实 server dry-run 仍得同一403，证据在 `target/prepare-home-r22f/evidence/r22j-reapply-server-dry-run.json`。未真正更新 Pod。统筹新增 Running/Succeeded 两例本机回归，当前均以该403失败，交原 W3 [局部修复提示词](../coordination/workers/R22J-W3-observe-existing-init.md)。只在缺失时创建，已有对象应校验并只读观察；不放宽准入、不代报 READY。无需新 W5 轮次。

仅停止了统筹的只读等待客户端，finally 正常退出会话；Runtime 与现有任务/租约、盘均保留，未手工抢占或清理。旧 workspace 3aaf7f16… 的释放保护409仍是独立已知问题，不将整段 Runtime 日志声明为无错误。修复后继续同一已授权阶段，无需重复范围确认或 NAS 基础试验。
