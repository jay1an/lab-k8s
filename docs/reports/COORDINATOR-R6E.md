# R6E统筹验收：任务未完成，工作区超时已定位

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
