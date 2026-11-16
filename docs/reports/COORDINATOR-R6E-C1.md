# C1验收（持续更新）

## 最新：C1已通过，进入C2剩余写权限对照

2026-11-16（新加坡）。原W2提交`131e701`已导入`a9e22ae`，离线流程、完整绑定与新入口清理均已修回源码。
C1本机验收通过，不返工A/B/C1；不是现网迁移或部署批准。

本次实际复跑：

- 原迁移实验14/14，worker退出0；独立观察18/18通过。
- 所有邮箱映射/两次冲突测试时本次Coder存活数为0，没有在约束被移除时启动官方Coder；
  约束恢复且validated后才启动，真实五位旧密码登录和新OIDC会话保持原A UUID。
- namespace/owner_label/home_claim均按契约非空；Policy四表和Coder用户ID/username、
  workspace/build/参数四组完整数据均保持，两份私有快照确实覆盖A/B工作区及完整Policy表，
  与统筹独立读出的实际数据一致，快照600、Keycloak日志600。
- 新入口cleanup测试2/2通过：清理失败令main返回1、原异常保留且确实调用清理。
- 子进程/两库由被测脚本正常收尾，coordinator_fallback_cleanup=false。

证据`target/review-round6-auth-finish/c1-85d71e41/review.json`及该目录原/独立baseline/after，
源码SHA `88aed69047091cfac6a24b703e65a62387b6b6736f2b759a40ae560ac55e8f88`。
只增强了独立观察的完整字段/快照检查，没有修改worker实现或替被测脚本做清理。
共享helper本轮未改，不重复原19项B回归、49项登录、Go/Portal/workspace或A清理全套。

原报告较早段落仍提“空email在线401探测”，新源码已删除该步骤；按离线SQL确认及实际14项
结果验收，不把旧段落当本次额外通过项。后续报告更新时清理旧文字即可，不阻碍C1关闭。

下一步仅原W2按`docs/coordination/workers/R6E-W2-C2-scopes.md`验证剩余scope读写矩阵：
跨owner非空读取、普通成员角色对照、逐项同一S/同目标/同body的RO拒绝与ALL真实成功。
不新增worker或分支，W1/W3/W4不返工；root、集群写/server dry-run、真实库/账号/已有Keycloak、
网关/DNS/TLS、NAS/配额与部署切流均未做，4190保留。真实NAS文件/PTY/IDE仍待现场。

## 前次记录（384ab9f，历史）

2026-11-15 UTC。原W2提交`384ab9f`已导入`f8f7454`，仍在`worker/w2-round6-auth-evidence`。
原13项已经实际复现、worker退出0；**C1尚未整体验收通过**。A/B既有结论保持，不重跑整套。

## 已接受的进展

- A/B确实通过官方API和内置Terraform provisioner建立真实template/version、workspace和
  succeeded build，参数分别非空cpu=4/cpu=3。Policy的subject/Home/binding/reservation在迁移前
  就已存在，binding中的workspace/build/template ID确实对应这些记录。
- 新标识采用不可变UUID，旧五位合成密码可登录；实际官方convert-login、全新OIDC会话后
  仍是原A UUID，数据库login_type=oidc，无替身A。B自身登录和工作区访问保持。
- 统筹独立保存完整Policy四表及Coder用户ID/username、workspace、build和parameter关联快照，
  迁移后八组完整比较都相同。不是只有空列表200，也没有把新同名账号当原账号。
- 共享helper新增raw上传及provisioner参数后，B的19项边界回归通过；没重跑无关Go/Portal/
  workspace全套或已关闭的A清理套件。
- 新模板的terraform fmt -check、离线init与validate也通过。

## 三组未关闭问题

1. **离线流程与报告不同。** 停止Coder后drop约束、构造空email行，但马上在缺约束状态下
   启动Coder；随后成功映射A及两次冲突更新B时，均有1个本次Coder进程活着；约束是在线恢复后
   才再次重启。原要求是在停机窗口完成构造/映射/恢复约束，再启动官方Coder，不能以13项通过
   代替所描述离线操作顺序。该行为只发生于本次随机库，没有触碰现网。
2. **绑定与快照证据不完整。** 两条binding的home_claim都仍是默认空串，未覆盖已有个人PVC引用；
   原policy_rows没有选择该字段、namespace等全量绑定字段。baseline.json也只有A/B UUID、
   A workspace/build、template/version和A参数，没有报告所称的B workspace/build与Home/binding。
   现有全量行未变化已被统筹验证，但不能把空字段当作有内容的引用迁移证明。
3. **新脚本没有完整保留A的清理约定。** keycloak.log实测0664；新main在try中计算返回0，
   finally只调用A.cleanup_databases，没有在清理失败后将非零结果向外传递（A自己的main有此处理，
   此脚本没有调用它）。本次正常收尾成功、统筹无保底清理，但DROP失败语义回归仍需修正。

## 实际复验

```sh
python3 scripts/review/r6ec1-migration-review.py
```

统筹只增加观察与私有完整快照，未修改worker源码或把失败动作改成成功。
本次原13/13，独立观察17项为11过6失败：缺约束启动1、在线映射/冲突3、空home_claim1、
Keycloak日志权限1。完整数据的八组比较全部通过；最后进程/两库由被测脚本收净，
coordinator_fallback_cleanup=false。结果退出1，证据：
`target/review-round6-auth-finish/c1-b492081c/review.json`、同目录
`independent-baseline.json`和`independent-after.json`。

初次统筹QA错误使用workspace_builds.created_by，实际固定schema为initiator_id；
已按原始migration修正后完整重跑。初次c1-a362883d中断是统筹查询问题，不算worker失败，
结果未改写；以上以完整c1-b492081c为准。

## 后续安排

原W2按`docs/coordination/workers/R6E-W2-C1-FIXES.md`只关闭上述三组C1问题，保持已过链路。
应用完整snapshot比较并填入契约要求的有内容home_claim；冲突需核对确实是唯一性错误。
C2剩余写权限对照等C1通过后再派，不新增worker/分支，不返工A/B。
这些是随机库中的身份关联证明，Policy行是合成绑定fixture，不是NFS/PVC/配额/实际准入执行证明。
root、集群写/server dry-run、真实账号/数据库/已有Keycloak、网关/DNS/TLS、NAS和部署切流未做，
4190与旧平台保留。
