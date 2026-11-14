# R6D统筹验收：转换流程通过，鉴权实验仍未完整通过

2026-11-14 UTC（新加坡已为11月15日）。原W2分支`worker/w2-round6-auth-finish`，
提交`e9a4489`，干净基线`9b4f69b`。三份源码/报告已导入集成点`45b9e92`。
本轮没有Go/前端/部署清单变更，无须重跑已通过的W1/W3/W4全部检查。
后续基线`coordination-round6-auth-evidence-v1`仍是鉴权补证基线，不是部署批准。

## 已接受的进展

- 真实Keycloak26.8.2、JDK25及固定官方Coder v2.38.7上的五位新建/重置、四位拒绝、
  新密码可用、旧密码失效、Cookie/CSRF基础用例保持通过。
- 原转换参数已经改成`oidc_merge_state`。随机Coder库实际`users.login_type=oidc`，
  丢弃旧会话后重新经真实IdP登录得到原UUID，合成Policy Home身份保持不变。
- 保留域email账号改名后，五位旧密码仍可登录；后续转换仍保留UUID、改名值和静态Home行。
- 当前官方schema拒绝空email（`users_email_not_empty`），这一约束已实际验证。
  但该用例只是在新schema里尝试写空值后被拒绝，**没有从旧空email数据映射到新标识**；
  不把它当旧库迁移演练，也没有非空workspace owner/binding的迁移证明。
- IdP停用后已有Coder Cookie仍有效、官方logout后该Cookie 401，这两条实际观察有效。
- 本次没有再跟踪生成目录；两个Policy测试库均加入正常清理列表。

## 独立复跑与三条额外检查

统筹只增加验收脚本`scripts/review/r6d-auth-review.py`，没有代改worker实验实现。

```sh
python3 scripts/review/r6d-auth-review.py \
  --worker-script /home/jay1an/coder/worktrees/w2-round6-auth-finish/services/lab-policy/scripts/experiment/auth5_oidc.py
```

使用实际回环Keycloak/Coder、三个随机库；worker原断言29/29、worker退出0，统筹额外检查
全部失败，因此**统筹验收退出1**。原29/29不能视为完整任务通过。
证据`target/review-round6-auth-finish/auth5-7e686493/review.json`：

| 验收检查 | 实际观察 | 判定 |
| --- | --- | --- |
| 密码重置检查的是同一用户 | reset Alice，随后`/users/me`返回Erin（erin-legacy） | 无效对照，未证明Alice会话影响 |
| 允许域内未知身份被拒绝 | 新建IdP qa-unbound，未预建Coder账号；登录后200且得到qa-unbound | 实验自动建号仍开启，不符合候选要求 |
| 外部回跳前确实完成登录 | 使用早前已停用的Alice，`/users/me`401、页面200 | 未完成登录，不能证明成功登录后的回跳处理 |

这些额外检查不改变协议响应、不模拟IdP/Coder，也没有修改原29个断言；未知身份用例是额外的
真实合成负例。域不匹配的Mallory实际403仍成立，但不能替代**允许域内未知subject**用例。

`browser_login`仍手拼整个CookieJar，并无form action或后续跳转目的地限制；
report写“标准CookieJar、受限回环目的地”不对应源码。日志虽0600，仍打印完整post-login URL，
没有完成code/state等信息的脱敏。当前仅视为本机协议实验，不是浏览器/TLS或生产配置验收。

## 未完成项与可重复的启动失败检查

W2报告明确仍未执行非空workspace/build/parameters scoped token正负例和API token撤销。
这些在前几轮已授权使用本机合成模板、内置provisioner和现成Terraform/provider，不能再以
“缺候选模板/集群输入”为外部阻塞。还缺IdP注销、Coder suspend和受控Lab回跳。

异常清理也未完整修复：`start_coderd`在Popen之后wait、成功后才将进程返回main。
wait异常时main的coderd仍为None，finally无法停止已启动的Coder子进程。

```sh
python3 scripts/review/r6d-auth-review.py --startup-only
```

该检查只用假的子进程和启动超时，不启动真实服务/数据库，实际退出1，
`startup-timeout-terminates-spawned-child=false`。正常路径补上三个库的清理列表，不等于异常清理通过。
统筹复跑包装器跟踪并清理了自己创建的三个库/进程/Keycloak副本；未清其他worker旧证据。

## 后续安排

原W2继续按`docs/coordination/workers/R6E-W2-auth-evidence.md`一次性补齐上述剩余证明。
已接受的转换/改名流程保留；W1/W3/W4无需返工，不新增worker，不替W2实现产品或实验。
W2-AUTH5-EVALUATION的旧章节仍写“尚未证明/缺JDK”，须标为历史，当前结论统一。

root、集群写/server dry-run、真实DB/账号迁移、已有Keycloak、NFS/配额、网关/DNS/TLS、
镜像导入与部署切流未执行。4190评审页保留；认证方案尚未正式接线，真实终端/IDE仍待现场。
