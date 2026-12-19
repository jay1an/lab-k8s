# R50 两节点离线启动检查

两台 T4 节点导入的 bootstrap、DAV 摘要与发布候选一致。禁用拉取、禁用出入站流量、无服务账号令牌的临时 Pod 在两个节点各出现两次 CreateContainerError。containerd 查找 docker.io/library/import-2026-12-19@sha256:… 失败，导入日志只有对应短名和 lab.local 名称。临时命名空间已清理。

在 01 开发目录执行以下命令。修复只补齐本轮两个摘要对应的本地别名，核对源、短名和目标，不覆盖已有别名。模拟重复执行与错误摘要拒绝通过。今后预置跳过已命名镜像的额外摘要别名。

```bash
bash scripts/operations/exchange_stage.sh --repair &&
python3 -IBu scripts/operations/exchange_cache.py
```

尚未实机修复。四个入口通过后继续临时身份和独立卷发布演练，正式交换区保持关闭。
