# R6E统筹验收（持续更新）

最新[C2核心验收](COORDINATOR-R6E-C2.md)已过：正常31/31、独立15/15、针对性5/5及单独故障注入通过；唯一新fixture格式小项随R7-W2补。用户已选定独立身份服务+官方Coder OIDC，进入[R7隔离候选](../coordination/workers/ROUND7-IDENTITY-CANDIDATE.md)，原W2/原W4，不新增worker/分支。A/B/C1不返工，现网未部署/切换，以下为历史。

最新结果见 [C1验收](COORDINATOR-R6E-C1.md)：原14、独立18、清理2均通过，C1已关闭。
原W2进入C2有效同目标读写权限对照，A/B/C1不返工。
以下保留此前记录。

## 较早续验：b64edf0，28过/1失败，下一批只做E6+E1

2026-11-15 UTC。原W2新提交`b64edf0`已导入`521c65a`；仅workspace实验和W2-R6E报告变化，
auth5_oidc/候选配置未变。**R6E仍未完成**，但E4基础测试有实质进展，不重做已经接受的部分。

统筹实际复跑提交源码（未编辑worker实现）：

```sh
python3 scripts/review/r6e-workspace-review.py
python3 scripts/review/r6e-workspace-review.py --diagnostic-renames
```

- 提交版复现**28过/1失败、退出1**。实际模板/非空workspace/build/cpu参数通过；
  专用owner账号的`workspace:read,template:read,user:read`凭据可读取自己和另一owner的
  实际workspace，部分写返回403/404，all凭据可创建/停止/删除自己的工作区。
  ro和ro-admin实际都由同一个首位owner账号签发，不能扩大为普通成员可读其他账号。
- 唯一失败的PATCH改名返回400，实际message为`Workspace renames are not enabled for this template.`；
  这是模板功能开关，不能当权限拒绝。job查询路由和owner核对已经修好并实际通过。
- 独立诊断只在**合成模板创建请求**中允许改名，再用同一账号的受限/all凭据对同一对象、
  同一请求作对照：受限返回500，detail包含授权失败，GET确认名字没改；all返回204且名字
  确实变化，随后all恢复原名204。固定源码patchWorkspace将数据库授权失败映射为500，
  属于官方版本的错误码兼容差异；本次没有发现受限凭据越权改名。
- 诊断仍保留原失败断言：worker原28/1；附加4项中3过、1失败，失败项是“拒绝返回403/404”。
  授权失败/未改动/all正对照三项实际成立，**不能声称提交实验全绿**，也不能把任意500白名单化。
  后续修测试时应分开记录安全属性与HTTP兼容问题，不改上游、不将所有500都算权限通过。

证据：`target/review-round6-evidence/submitted-5d1a91ce/review.json`、
`target/review-round6-evidence/rename-diagnostic-0d9dc236/review.json`。
前一次rename诊断`rename-diagnostic-2ab02db8`仅检查状态和数据；为确认500究竟是否授权失败，
补充错误类别检查后再跑一次，以上以最终诊断为准。所有库/进程/cache只清理本次拥有的资源。

E4尚不能整体关闭：缺受限start/改规格及用户/模板更新等必测写，部分all对照用了其他对象/名字，
没有逐项同目标正对照；没有实际核验写拒绝后数据库全无变化，且未做有数据workspace的身份转换。
owner读取证明可作为后续候选凭据输入，不能直接签发或部署生产owner凭据。

E1/E2/E3/E5/E6仍未执行或未修，W2报告已承认；没有因“工作结束”将它们当通过。
原日志/结果`run-6f44a847`实测权限**0664**，并非报告所称0600；统筹包装器自己的0700/0600
隔离措施不等于worker独立脚本已经完成私有输出与清理。本轮无Go/前端/模板内容变更，不重复
已通过模块检查或上轮相同HCL的fmt/validate。

统筹调整为小批次：**A先E6清理+E1撤销矩阵**，再安排B的E2/E3、C的E5/E4余项。
待办总范围不变，不新增worker/分支；原W2仍在`worker/w2-round6-auth-evidence`继续。
A批唯一入口：`docs/coordination/workers/R6E-W2-A-session-cleanup.md`，交`W2-R6E-A.md`。
此前“本次一次性完成六项”的派工粒度被此调整取代，未做项仍未验收，原完整要求继续保留。
root、集群写/server dry-run、真实账号/库/已有Keycloak/网关/NFS/配额/部署切流均未执行，4190保留。

## 首次验收记录（0e4c180，历史）

2026-11-15 UTC。原W2提交`0e4c180`，分支`worker/w2-round6-auth-evidence`，
共同基线`coordination-round6-auth-evidence-v1`（`3f2afee`），小提交已导入`06f87a7`。
本次只有新增workspace实验和W2-R6E报告；原auth5_oidc、鉴权配置均未修改。
R6E报告诚实标为部分完成，**本轮尚未通过，不进入部署/正式接线**。

## 逐项状态

| 原验收项 | 本次实际交付 |
| --- | --- |
| E1 同账号A的Cookie/API token撤销矩阵，B对照 | 未执行，原错用户断言仍在 |
| E2 signup=false下绑定账号可用、允许域未知subject被拒 | 未执行，原实验仍true |
| E3 完成登录后的受控Lab回跳、Cookie与日志处理 | 未执行，原无效对照/调试路径仍在 |
| E4 非空workspace/build/parameters + scoped token | 新增模板/工作区实验；提交版卡在错误轮询接口，且源码尚无token生成/正负权限断言 |
| E5 旧空email行到保留域标识的一次性迁移演练 | 未执行 |
| E6 启动超时/中断清理 | 原oidc实验未改，之前已复现的进程泄漏路径仍在 |

已接受的五位密码/转换/改名/静态Home证据继续保留，不重跑原29项；本轮无Go/前端变化，
不重跑W1/W3/W4已通过的测试。W2-AUTH5-EVALUATION也未更新，不能作为当前统一结论。

## 超时的实际原因

`auth5_workspace.py:wait_job`请求`/api/v2/provisionerjobs/<id>`，并静默忽略非200响应。
固定官方源码`codersdk/organizations.go:OrganizationProvisionerJob`实际使用
`/api/v2/organizations/<org_id>/provisionerjobs/<job_id>`；
也可以读取templateversion/workspacebuild对象内的job。官方终态拼写为`canceled`，不是cancelled。

新增统筹QA `scripts/review/r6e-workspace-review.py`，只改独立测试进程的请求路径，
没有编辑worker/product源文件。所有服务只回环、随机合成库、独立Coder config/cache、
现成Terraform/provider镜像，无Kubernetes/真实计算资源。

```sh
python3 scripts/review/r6e-workspace-review.py
python3 scripts/review/r6e-workspace-review.py --diagnostic-path
```

| 模式 | 实际结果 |
| --- | --- |
| 提交版（缩短无效轮询至2秒，避免再等120秒） | 前两项201通过；4次任务查询均404，脚本RuntimeError退出1；额外读取正确接口为200、job=succeeded |
| 独立诊断（只修正发出的查询URL） | 任务查询均200；模板导入、workspace build等原9项全过；独立核对实际workspace ID/owner及非空cpu=4参数两项全过；退出0 |

证据位于忽略目录：`target/review-round6-evidence/submitted-3e91ca5d/review.json`、
`target/review-round6-evidence/diagnostic-9a5e1500/review.json`。
两次均清理仅自己创建的一个库/进程/cache；日志目录0700、文件0600，未提交凭据或原始环境。

结论：这个超时不是模板输入不足或等待太短；任务实际完成，脚本查错接口。
生成模板的`terraform fmt -check`、离线init与validate也通过。
现成环境足以完成非空workspace基础流程，但**诊断不是worker源码已修**，
9+2也不包括跨owner/scoped token、迁移和会话矩阵，不能算E4整体通过。
原`workspace-owner-and-id`还只检查“参数请求200或ID非空”，未比对实际owner，须修断言。

## 继续同一R6E，不另开轮次

新增明确续办指令`docs/coordination/workers/R6E-W2-CONTINUE.md`，沿用原R6E完整E1–E6。
原W2在`worker/w2-round6-auth-evidence`继续；本次不新建worker或任务分支，不重派W1/W3/W4。
先完成不依赖workspace的E6/E1/E2/E3及E5元数据演练，再完成E4及带数据转换；一个阶段失败也应继续其他
独立阶段，不能把未执行的大部分项目写成“下一轮”。保留失败证据，完整复测后更新W2-R6E报告。

统筹仅指导/合成/验收，不代修实现。root、集群写/server dry-run、真实DB/账号迁移、
已有Keycloak、NFS/配额、网关/DNS/TLS、镜像导入与切流均未执行；4190与旧平台保留。
