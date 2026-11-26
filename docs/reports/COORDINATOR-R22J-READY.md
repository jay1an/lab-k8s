# R22J：已调度 init 观察修复通过，单 Runtime 镜像待终端导入

2026-11-26。W3 `a8890cc`/报告 `3ac049e` 已合入中央 `8e10eea`、`934db29`。已有 init 先 GET，校验当前 owner/claim/PVC/task/attempt/镜像/POSIX 身份后只观察，缺失才创建；准入规则和任务协议未放宽。controller/admission 独立复测通过，包括统筹 Running/Succeeded 不 PATCH、默认时钟以及 W3 缺失时创建/错 PVC 不采用回归，无需新 W5 轮次。

已从 `934db29` 实际构建静态 amd64 binary 和一个 Runtime OCI，复用 r10 缓存、无下载。包在 `/home/jay1an/coder/development/target/prepare-runtime-r22j`，173.3 MiB、非 root65532。镜像原生引用 `localhost/lab-runtime@sha256:28d2fd9116bf0bd97472751783aa6777a0389b015c397bb33686b93f8dcb9c89`。导入/发布入口只允许单 Runtime，八份 PVC UID/spec、实际四 owner/POD_NAME、门户保留与真实部署 server dry-run 均通过。

现场仍是上一轮 R22H 镜像、Ready；三节点 Ready。R22H 真实 init exit0 的磁盘证据保留，但 Home 的完成回报尚未通过，CPU/用户手动备份尚未执行；没有代报 READY、清账本或删除磁盘。

节点缓存导入仍由用户在控制节点终端输入 sudo 密码；同一完整阶段已有授权，不再申请范围确认：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-runtime-r22j/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-runtime-r22j --execute
```

预期 imported=true/count=1。之后统筹执行包内 publish_runtime.py 同 bundle --execute，仅换 image；再用 operator/verify_homes.py 观察现有任务、正常等待旧租约，不重复申请盘/初始化报告。两 Home 实际 READY 后继续已授权 CPU 共享/隔离/停止重建和手动 NAS 备份。所有 worker 无新任务；不再跑存储基础矩阵、NAS 独立恢复或额外文件校验。
