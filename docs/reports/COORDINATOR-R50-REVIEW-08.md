# R50 第八轮 · 发布身份隔离验收通过

2026-12-19，中央 c54b8a81。合入 W3 第七轮 1391a7fa 和第八轮 ac88198c 相对 b098def3 的 12 个文件，逐个与工作树比对一致。未改动其他工作树及 W5 的变更，未推送或部署。

## 验收结果

- 模拟准入使用肯定的 Policy 决策。正常 Coder 创建请求通过。初始化账号提交普通工作区 Pod、DAV 账号提交普通工作区 Deployment 均被拒绝，两个拒绝用例调用普通 Policy 的次数都是零。原样清单、交叉身份拒绝、控制器链和绑定均通过。
- 合流后重跑 Runtime 全测，11 个含测试的包通过。组合检查 9/9，PVC 生命周期四项通过，覆盖 pending、ready、UID 不匹配、撤权后禁止重建。
- 服务端 dry-run 通过，包括 webhook、两组 Role 和 RoleBinding、Cloud 网络策略、初始化 Pod 与 DAV Deployment。服务端补齐默认字段后重放本地 Handler 测试通过。
- 在临时命名空间 r50-check-2d9a7b8b33d5 通过 Kubernetes 授权检查验证两个角色的权限边界，撤销两个角色绑定后创建权限消失。已确认临时命名空间删除。两个工作区各 1/1、Cloud 4/4，四个现有 home 备份在 30 小时内。

## 复测与范围

中央目录执行以下命令。最后两条需要授权集群上下文。最后一条会创建和清理临时权限资源。

```bash
(cd services/lab-runtime && go test ./... -count=1)
bash scripts/review/r50/combine.sh --central
bash scripts/review/r50/pilot.sh --central
bash scripts/review/r50/pilot.sh --central --lifecycle
bash scripts/review/r50/pilot.sh --central --server-dry-run
python3 -IB scripts/operations/exchange_lifecycle.py --rbac-only
```

本轮真实集群校验了 RBAC 授权及清单格式。普通工作区拒绝用例使用本地候选准入代码和模拟 API，未在正式集群注册候选 webhook。下一阶段用隔离范围验证实际 webhook、固定镜像、独立发布身份和完整卷生命周期，再验证交换区日备及恢复。正式学生账号未绑定交换区。
