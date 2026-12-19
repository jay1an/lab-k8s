# R50 第五轮共同接口

先读中央 /home/jay1an/coder/development 的 AGENTS.md、CONTRIBUTING.md、docs/STATUS.md、docs/reports/COORDINATOR-R50-PREFLIGHT.md、docs/coordination/workers/r50-exchange/fixtures.json 与本目录 README.md。中央产品基线 c32f1400。各自先核对 git status、git log，保留无关修改，不整树同步。三人并行，只读其他模块。默认关闭。限本地临时数据，不 sudo，不操作真实集群、NAS、凭据、用户文件，不发布或推送。按明确路径先提交代码，再单独提交指定报告，回复两次提交号、复现测试、剩余事项与回退。跨树合流及集群操作由统筹负责。

共享约定沿用原 pending/ready/撤权及 W2 API。计算 Pod 和模板显式 nodeSelector 为 lab.example/role=compute，不用 nodeName。独立交换卷 10Gi RWX Filesystem，StorageClass lab-exchange-longhorn，PVC 元数据见中央 deploy/platform/exchange_longhorn/contract.py 的 pending_pvc，PV 名来自动态供应，真实句柄 pvc-<uuid>。现网 CSI 供应账号 system:serviceaccount:longhorn-system:longhorn-csi-service-account。合成发布者按原测试 lab-publisher/exchange，实际由统筹配置，无默认特权。普通工作区不允许根挂载。

W1 初始化 Pod 名 exchange-bootstrap-<storage_id>，标签沿用 app=lab-exchange-bootstrap、lab.example/storage-id 和 lab.example/generation，另加 lab.example/owner-id。只在 pending 且专属卷已 Bound 时使用。单容器 bootstrap，固定镜像摘要、无 command 覆盖，镜像入口执行随镜像封装的原初始化逻辑。args 顺序固定为 UID、GID、storage_id、claim、coder_uuid、pvc_uid、volume_handle、generation，均为字符串。UID=GID=posix_uid，唯一 PVC 挂 /bootstrap，保留原有非 root 限制，关闭服务账号 token 和 service links。requests CPU 50m、内存 64Mi、临时盘 64Mi，limits 250m、256Mi、128Mi。完成后清理初始化 Pod 再启动 DAV，二者不同时占用管理额度。离线测试镜像 lab.local/lab-exchange-bootstrap@sha256: 后接 64 个 a，仅测试。

W4 的 DAV 镜像由配置传入 lab.local/lab-exchange-dav@sha256:<64位小写hex>，测试用 64 个 b，实际发布另行构建。保留现有名称、标签、参数和 Secret 命名约定。W3 以独立配置绑定允许的两个镜像，配合真实工作负载准入验证。严禁将合成摘要用于真实部署。
