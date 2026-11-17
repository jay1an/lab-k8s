# 原 W3：按现网免费版收尾发布，不重做模板

沿用原树/分支，安全合入 `coordination-round13g-review-v1`。先读 `docs/reports/COORDINATOR-R13G.md`。W1 已通过关闭，W4 已上线，只有你继续。模板参数/CPU validation/CA TLS/不创建共享 ConfigMap 已通过，不重写这些部分，不盘点缓存、不做整包 SHA。

统筹真实只读查到当前 Coder v2.38.7 没有 template_rbac 许可，证据 `docs/coordination/fixtures/r13g-coder-capability.json`。不能再依靠合成服务 200 宣称精细 ACL 可用。

1. 修正已有精细 ACL 分支：官方 `target/review-round1/coder/codersdk/templates.go` 的 UpdateTemplateACL 是 `PATCH /api/v2/templates/{id}/acl`、`user_perms/group_perms`，不是 PUT/user_acl。模板 ACL 读回 JSON 是 users/group。发布前先查 entitlements，未授权明确 blocked 且不进行模板写入；若授权存在，则正确请求并读回两个用户 use 权、无额外用户/组，不靠单个 2xx。用官方返回结构的协议 fixture，别让测试接受不存在的方法或字段。
2. 免费版准备一个 **显式选择的 Policy gate 模式**（或同等可执行方案），不在 ACL 出错后自动降级。已有官方 Coder+独立 Policy/Runtime 路线不变：可信模板不可被普通成员编辑，owner/template/version/Home/额度/Grant 来自实际官方观察和服务端配置，Kube RBAC/准入只保护两试点 owner。交实际模板/version ID 的登记输出/接线计划，不能只在报告里说“helper 会控制”。无需改 W2 模块或购买/模拟许可。
   - 免费模式必须如实写出：模板可能对组织成员可见；未经批准的账号即使提交 Coder workspace/build，也必须在 gate 阶段失败，不能产生 Pod/资源占用。这与“两账号独享模板 ACL”不同，输出不能混称。
   - 给可审查的明确模式参数、默认拒绝和联合启用步骤；只在本机隔离验证，现网是否启用该可见范围由联合窗口确认。允许继续保持未发布，不绕许可、不改官方二进制、不靠 SQL 修改 Coder 权限。
3. 恢复原来精确的 500 分类（仅模板更新已知 detail）与 PATCH 前后字段不变检查。任意 500、非 JSON、未知 detail、权限读回不一致均失败；当前 `denied = st in (403,404,500)` 已被真实函数故障注入证明假绿。确认成员不能编辑模板，以及第三普通用户在免费模式下不能获得实际 Pod/资源。
4. 更新 JOINT-STEPS：额度投影真正排在发布/创建之前；CA 用 namespace/bootstrap 的已有 ConfigMap；缓存已在节点则无需重导。保留用户 24CPU/64GiB/100GiB 预算，不能零额度重 seed。不是再写一个“先做”的脚注。

中央 `r13f-entry-probes.py` 已改为用 **实际 W1 安装器**，在公共 tag 下可运行，不再是“缺 W1 目录”；`r13g-publisher-errors.py` 有未知500/错误ACL负例及真实私有CA握手。可按显式模式更新复现入口，但不能删除错误拒绝/权限效果判据。精细 ACL 模式未授权应先失败；免费模式需正例和第三身份 gate 拒绝证据，不能以端口关闭算执行成功。不要重跑已经通过的完整认证/门户矩阵。

交短报告 `docs/reports/W3-R13H.md`：实际通过与待联合范围分开。无 sudo/真实库/账号/Secret/模板/工作区/集群写，不读 live 私密，不新增 worker。
