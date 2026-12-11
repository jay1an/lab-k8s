# R44 内测开通候选复审

2026-12-11 新加坡时间。W1 `9e93665`、`21dbc4a`，W2 `e4a16d3`、`67d7af1`，W3 `5849ec7`、`d1f0fa9`，W4 `a94a9c1`、`cfccf0d`。

| 项目 | 复测结果 |
| --- | --- |
| W1 | 3 个本地测试通过。附加夹具复现真实测试身份被视作非法占位值、现有通配允许规则仍匹配学生及陈旧备份仍为 `ok`。现场只读查询确认 `nas-main` 的最新 Completed 为 2026-12-02 20:45 SGT。VPN 扩围和备份判据待修订。 |
| W2 | 认证请求与实际 Policy 公共/内部契约不匹配。用真实的 `NOT_CONFIGURED` 状态回放，脚本 `home_requested=true` 且 POST 次数为 0。源码缺少 Runtime namespace readiness 检查。最小开通待修订。 |
| W3 | 账号增量、出网探针 6 项、双工作区渲染通过。现场操作单的整份基线 apply 回退需要缩到修改字段。模拟策略同名替换后发现删除只按名字提交。到期注解未连到撤回逻辑。首个成员与出网候选分别修订。 |
| W4 | 指南及报告已合流，入口文案与现有实验室账号一致。合流后类型检查和指南测试通过。 |

W2/W3 的最小候选通过复审后冻结 R44 给 W5。独立普通验收账号的现场开通继续采用用户已批准的顺序。W1 校外策略与 R45 Nextcloud 的准备可并行。Nextcloud 在用户确认的 `192.168.1.205:8080` 返回 34.0.6 状态，云盘入口和 NAS/身份方案见 [R45 派工](../coordination/workers/R45-NEXTCLOUD-SSO.md)。

## 第二次复审

W1 `5157d69`、W2 `8a3511a`、W3 `b7a026a`。W1 两项测试、W3 准入和清理用例、6 项出站探针测试及双工作区渲染均通过。统筹附加复测发现以下差异：

- W1 已有 ACL 宽规则负例通过，但将宽权限放在 `grants` 字段仍会被接受，学生 VPN 候选继续等待有效权限验证。
- W2 使用 fixture 模拟额度 PATCH 409，随后仍使用 `limits_applied=true` 成功退出。Storage 登记目前复用公共入口，需按实际内部监听核验。此前公共认证头及 Home `NOT_CONFIGURED` 的修订已具备。
- W3 用假 `kubectl` 复现默认调用发送 PATCH、单独 `--dry-run` 无 API 请求、已应用对象的逆向回退判断为 `skip`。随后在本机模拟 API 捕获真实 `kubectl` 发送的 DELETE，发现 `delete -f` 请求体只含 `propagationPolicy`/`dryRun`，没有 UID 前置条件。未对现网运行这些操作。

依次修正 W2/W3 的最小候选，再交 W5。全部用例及接线要求见 [第二次修订提示词](../coordination/workers/R44-REVIEW-FINAL-GATES.md)。本次收到的是 R44 修订，R45 工作树尚未出现可验收提交。

## 首个 CPU 账号候选冻结

固定验收版本 `9c6e3442734a562943e4ab850f28c735767dbcaf`，包含 W2 `19cf0f7` 的开通修订、W3 `003be01` 的最小准入候选和统筹现场接线修正。W2 公共与内部监听分开，额度冲突中止，明确 CPU 试用的零 GPU 与 Scratch。开通工具只报告 API READY，PVC Bound 另行验证。当前 6 项开通回归通过。

W3 在现场试算时复现 5 个准入选择器的列表顺序与 Runtime 参数不同，原候选误判冲突，逆向补丁也会改变列表原有顺序。合流版从每个字段的实际 test/replace 值判定状态。逆向保留精确原值及 UID test。模拟应用并回退后，完整对象与基线一致。默认、服务端试算和显式执行三种模式测试通过。用合成第五个 UUID 对 4 个现网对象完成了服务端试算，回读的 4 个对象 UID 和配置均与基线一致。证据在 `target/r44-freeze-review.mvZfb7bD/` 的 `server-dry-run.log`、`dry-run-readback.json`。

W1 `2f43312` 的两项测试通过。现网备份约 219 小时，超出候选 RPO。已知匹配学生的 `grants` 会拒绝，但附加夹具中的设备标签等未解析来源仍会通过，因此校外 VPN 候选继续单独验收。R43 出网渲染保持原版本，W3 的新出网和 GPU 扩围候选留待其各自联验。见 [W5 固定版提示词](../coordination/workers/R44-W5-TRIAL-ACCEPTANCE.md)。账号与个人盘现场开通在 W5 通过后执行。
