# R41R 停止历史修订验收与上线准备

中央产品版本 `1d854cada854d45329b4a242ff2cc693a42d3884`。在 `86bddf1` 的产品基线上验收 W2 的 `1bf95c1`、`c924c97`、`1665b8f` 后合入。范围为 Policy 工作区列表的只读授权展示。

## 复测结果

- 2026-12-11 使用现网 Policy 只读凭据分别读取 `r22b` 原借卡工作区详情和构建历史，两个请求均为 HTTP 200。最新构建 `#2 stop/stopped/job.succeeded`，前序 `#1 start/running/job.succeeded`。
- 使用真实 Coder 响应、候选 `coderaccess.Client`、Policy HTTP handler 和独立 PostgreSQL 回放。旧构建的测试账本含实际关联的临时授权和已释放预留。停止正例返回 `released`，同模板重启省略旧授权与旧预留。原四个失败场景全部通过，覆盖重启过程历史先变、缺失相邻构建、前序类型错误、前序归属错误。停机正例与八个反例全部通过。门户组件 7 项通过，包含「临时额度：已释放」。生产工作区维持原状态，重启场景在隔离环境回放。
- Policy 目标 HTTP、账本、Coder 适配器与 CLI 测试通过。额外运行全量 HTTP 测试时，旧 Home 迁移用例清除迁移登记后保留新列，触发 migration 0030 重复列错误。相同错误在现网上线基线 `86bddf1` 的独立库复现。本轮源代码没有数据库迁移调整。

## 上线包

`target/prepare-policy-r41r-1d854ca.dvGuoUVX/`。仅含本轮需导入的 Policy 镜像 `localhost/lab-policy@sha256:ecdae6a84acf58fe4e312b0f31de3a3e9a31d1c5211856b5a765d5fc2d1b3238`。镜像从固定版本构建，UID 65532 启动访问 `/healthz` 200，独立库 schema 30。服务端 dry-run 对比完整 Deployment spec，唯一差异为 Policy 镜像。包内附导入、切换、就绪检查及反向镜像补丁。

现网 Policy 仍为 `86bddf1` 对应镜像，1 个就绪副本。下一发布窗口先备份 Policy 库，再由控制节点导入一个镜像并更新 Policy。发布后使用原 `r22b` 已停止工作区核对门户状态，自动停止沿用已发布的试点范围。
