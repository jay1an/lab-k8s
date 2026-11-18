# R15G 现场：Runtime 已更新，真实模板导入仍有一处阻塞

2026-11-18，新加坡时间。用户已完成单 Runtime 镜像导入并回复 imported=true，统筹读取实际导入记录后继续已批准的 CPU 阶段。本次没有新下载，也没有新的 root 步骤。

## 已执行并通过

- 单 Runtime 切换到 `localhost/lab-runtime@sha256:7266cc33e892cb5301e7d0e7fb5e526bb3425f1f0570670c2af348f9ecd36a5c`，rollout 成功，两 NamespaceReady/HomeReady 保持。
- 用当前源码重新渲染阶段 B，核对运行中证书与原 TLS 文件一致、三个 webhook 和两个静态策略只选择原两 owner，真实 server dry-run 后应用五个准入对象并复用两个公开 CA ConfigMap。
- 真实 API dry-run：以实际 provisioner 身份提交带规范安全上下文、compute selector、Recreate、正确个人 claim 的未登记工作区 Deployment，Runtime 经 Policy 返回 `ACCESS_DENIED: this workspace has no trusted binding`。没有创建对象，证明该范围的 webhook TLS/服务/策略链能工作；不能把这项拒绝证明写成合法工作区已启动。
- 真实浏览器独立上下文完成成员 OIDC 登录，使用正式 CA，无 TLS override；成员仍看到 READY/100GiB。该测试会话已通过官方 logout 撤销、临时 token 文件删除，未碰用户原浏览器会话。
- 写入前保存 Policy 私有备份并核对备份目录；调用同版官方 Coder 的临时回环维护实例取得 owner 会话，仅用于受控模板官方 API，所有维护实例均退出并 wait、会话 logout。公开 OIDC-only、普通成员角色和服务 RO token未更改。

## 实际阻塞：模板导入不是空 transition

实际使用 `publish_template.py --mode free-gate` 上传当前完整模板、CPU 2 vCPU/4GiB/0 GPU profile、仅一个缓存 CPU image catalog、公开 CA map。三个 provider 从既有离线 mirror 初始化成功，没有下载或缺 provider 问题。

官方导入 job `155e72e2-0b1d-44fc-8101-8a58d09fef63`、未关联模板的 version `5d2c066c-2eac-4200-acd0-578a9b555e80` 实际 FAILED：

```text
template import provision for start: ... terraform plan: exit status 1
data.external.lab_policy_admit[0]: Refreshing...
Program: /opt/lab/runtime/bin/lab-policy-helper
lab-policy-helper: CODER_WORKSPACE_ID and CODER_WORKSPACE_BUILD_ID are required; run this from a Coder template
```

当前模板把 `transition == ""/null` 视作 preview，所有 start 都调用真实 admit。官方导入执行模拟 start/stop 规划，导入没有真实 workspace/build ID，所以不符合该假设。此前八项 mock-provider 测试没有覆盖这个官方导入上下文；不修改 helper 为缺编号时直接允许，也不关准入。

没有创建模板对象，未登记/开放 CPU pool，没有用户 Pod，创建/停止/删除和文件保留尚未执行。失败的导入版本保留作证据，不伪造成功状态。实际缓存镜像与 Runtime 更新继续有效，不需要因此重做整包或用户终端导入。

## 保留与后续

- 现场再次逐项比对：14PV/14PVC 的 UID/spec/Bound 全保留，原其他控制器 UID/spec 不变，两 Namespace 无 Pod；两 Home/预算/ledger/resource_pools/pool_templates 与写前一致。三个存储 unit 均 active。
- 健康的准入保持限定在两名试点用户，其他命名空间不在此次范围；Runtime 保留运行。没有 Home/NFS/配额/凭据/网关变更。
- 仅恢复原 W3 做 [真实导入小修](../coordination/workers/R15G-W3-real-import.md)，先完成官方 v2.38.7 的真实本机导入验证，不能继续只用 mock transition="" 当导入证明。W1/W2/W4 可按已有 R15G 同时继续，不依赖此修复；CPU 模板修复也不等 GPU wire 或新镜像。

操作源码补充 `deploy/coder-candidate/platform/cpu-pilot/trial_support.py`：复用已验收的私有官方维护路径与 Policy 角色执行通道，无导入副作用；已实际验证会话身份、关闭及只读查询。私有证据目录 `target/prepare-cpu-r15f`，其中实际结论为 `evidence/live-result.json`，只读错误摘录为 `evidence/template-import-failure.txt`；worker 不读取 private 或真实凭据。
