# 开发与协作

- 从当前集成基线开始，用功能分支完成代码、文档和验证。检查工作区并保留既有改动。
- 新开发按 [ADR-002](docs/coordination/ADR-002-OFFICIAL-CODER.md) 使用固定官方 Coder 成品，Lab 服务和 Portal 独立构建，不给上游 Go/React 加补丁。旧 [构建与回滚手册](deploy/coder-pilot/cluster-dashboard/README.md) 仅保留供现网恢复参考。运行受影响的 Go 和前端检查，并核对 Linux amd64 发布产物；当前派工入口为 [第五轮](docs/coordination/workers/ROUND5.md)。
- Terraform 模板变更至少执行 `terraform fmt -check` 和 `terraform validate`。在集群验收时用普通账号验证创建、连接、停止、重建与个人数据保留；检查验收工作区的 Coder 记录和 Kubernetes 对象。
- 存储和网络的专项验证见 [NFS 存储手册](deploy/storage/README.md) 和 [Coder 部署手册](deploy/coder-pilot/README.md)。
- 发布前审阅版本、变更清单和回滚。集群 dry-run、隔离试点和现网验收各记录实际结果。私有配置和验收输出存放在忽略的 `target/` 目录。
- 完成后更新 [项目状态](docs/STATUS.md)。用户要求并行时，明确每个会话的范围、基线与验收条件，用独立 worktree 开发。
- 后续下载先复用缓存，再选中国大陆可访问的可信镜像源，官方直连可用则直连，代理最后降级；在途任务不切源重下。原总5MB/s与共享队列保持，配置仅作用于本次任务，详情见 [镜像下载约束](docs/coordination/IMAGE-ENVIRONMENTS-R15.md)。
