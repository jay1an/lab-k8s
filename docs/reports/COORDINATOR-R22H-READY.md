# R22H：默认时钟修复通过，单 Runtime 更新包准备完成

2026-11-26。已接受 W3 `a0d64ba` 和报告 `f9bcae3`，合入中央 `f4e20e9`、`b4e461e`。`processHomeTask` 改用已有 `c.now()`，默认 Now=nil 的统筹回归保留；controller/admission 两包独立执行全部通过，无需再派 W5。

从中央 `b4e461e` 实际构建 Linux/amd64 静态 Runtime，复用本机 `localhost/lab-runtime:r10-v1` 缓存，无下载。实际 OCI 归档约 173.3 MiB，USER 65532:65532，来源标签正确。目录：

`/home/jay1an/coder/development/target/prepare-runtime-r22h`

部署引用：`localhost/lab-runtime@sha256:6a57ebe868231cfe28310c4fafa3fcd5677c6bda135a1e136fdf5e51054118b2`。该摘要是容器运行所需的原生镜像引用，没有另加文件 SHA 校验流程。

包内导入器/发布器沿用已有 R21U 操作入口，仅将目标收窄为一个 Runtime。只读预检与真实部署 image patch 的 server dry-run 均通过。发布检查当前部署 UID/Pod 配置，保留四 owner、POD_NAME、八份 PVC 完整 spec/UID 及门户配置；只替换 Runtime 镜像。三节点 Ready、旧 Runtime Ready；正常管理员 HTTPS OIDC/API 实查 r22a/r22b Home 都仍 PROVISIONING。

## 终端导入后续接

节点缓存写入需要用户在控制节点终端 sudo，不能通过特权 Pod 绕过。无需为已有完整授权再次确认范围：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-runtime-r22h/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-runtime-r22h --execute
```

预期 `imported=true,count=1,services_updated=false`。随后统筹运行包内 `tools/publish_runtime.py --bundle <同目录> --execute`，等待 Ready 并核实真实 init/同一 PVC/Home READY，旧租约按正常过期续接；不重建账号或磁盘、不清任务账本。再继续已经授权的 CPU 共享/隔离/停止重建及用户手动 NAS 备份，自动备份/GPU 不在本次完成范围。

当前尚未导入或发布镜像、两 Home 尚未完成初始化；不得将本机通过写成现场试点通过。所有 worker 本轮无需新任务。保护旧 NFS/default、数据/额度/兼容路由；不重跑已过 NAS 独立恢复或旧矩阵。
