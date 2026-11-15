# R6E-A验收：基础流程进展已接受，注销请求与清理仍需修正

2026-11-15 UTC。原W2提交`4247ece`，继续`worker/w2-round6-auth-evidence`。
报告实际仍写入W2-R6E.md，统筹已读取；不因文件名不同否定有效证据。
只涉及独立实验/报告，没有Go/Portal或现网部署变更，不重跑其他worker已经通过的检查。

## 本次实际通过的基础流程

- 提交版auth实验47/47、workspace实验30/30均已复现，两个worker程序返回0。
  这只是已写断言的结果，不能替代独立检查或证明R6E全部完成。
- 同一随机库关闭signups后，绑定Bob仍以原UUID登录；允许域内未知身份登录流403、
  `/users/me`401、用户行数不变；已接收E2的这组基础证据，不再重复派它。
- 启用账号完成认证后，`/lab/`正常回跳、外部与协议相对回跳留在本地；E3功能流程成立，
  但URL客户端限制还未通过（见后文），不能升级为浏览器/TLS或生产安全证明。
- 旧空email合成行映射到保留域、恢复约束后可用旧五位密码，再转OIDC保持UUID；这是E5
  基础元数据证明。该用户无workspace，Home在email映射后才插入，因此有数据迁移仍待C批。
- E4原30项通过，包含固定官方版本的500+rbac错误分支；不能据此关闭仍未写的start/改规格/
  用户模板更新、逐项同目标all对照和带数据转换等旧待办，也不能把任意500算授权拒绝。

## A批的关键假阳性：IdP注销实际404

统筹QA `scripts/review/r6d-auth-review.py --matrix-probes`在实际Keycloak/Coder上逐行检查：
动作成功码、同一A的Cookie/API token前后ID、B Cookie前后ID，全部独立读取。

| 动作 | 原提交动作HTTP | A Cookie后 | A token后 | B Cookie后 |
| --- | --- | --- | --- | --- |
| IdP改密 | 204 | 200 | 200 | 200 |
| IdP停用 | 204 | 200 | 200 | 200 |
| IdP会话注销 | **404** | 200 | 200 | 200 |
| Coder logout | 200 | 401 | 200 | 200 |
| Coder suspend | 200 | 401 | 401 | 200 |
| 删除A API key | 204 | 200 | 401 | 200 |

原请求是`DELETE /admin/realms/<realm>/users/<id>/sessions`，没有成功注销。
`observe()`只断言A Cookie，忽略记录的A token/B Cookie与动作状态；suspend用例也只断言
管理API200。因此原47/47不能证明完整六行。B API token对照尚未创建，未声称它通过。

独立诊断只将本次发出的IdP注销改为`POST .../users/<id>/logout`，不编辑worker源文件：
真实返回204，六行动作及前后身份检查全部成立；重置/停用/正确IdP注销均不自动撤销Coder，
Coder logout令被测Cookie401、被测API token仍200，suspend令A Cookie/token均401，删除key只撤目标token。
解除suspend后、删除key之前也实际确认A token仍200，排除了“本来已失效”的假阳性。
这证明了待写回的正确流程，不是原提交已经修好。正式运营的停用/全局撤销需显式Coder处置。

## 清理与URL保护的独立检查

- 普通启动检查异常→terminate/wait的helper故障注入**已通过**。
- 首次wait超时→kill分支**失败**：kill后缺wait；正常分支通过不能替代这个分支。
- 原输出目录`run-7a7582a0`为0775、results.json为0664，尚未达到0700/0600；
  worker也未交真实Ctrl-C残留及DROP失败验证。统筹包装器自己的保护/清理不算worker实现。
- `CREATE DATABASE`实际上已经在main的try内，不能按报告所称的“DB异常前Keycloak没保护”
  去修不存在的同一路径；应检查真实启动/中断/kill/wait/创建成功登记及清理失败结果。
- 纯函数调用guard、不发任何网络请求：外部主机拒绝通过，未登记的loopback端口和file scheme
  仍被接受；仅检查hostname也无法控制urllib隐式跳转。E3客户端来源限制留B批，不在A扩任务。

## 证据与后续

| 证据 | 结果 |
| --- | --- |
| `auth5-dc72c1c6/review.json` | 原47/47；有效矩阵5/6，IdP注销404 |
| `auth5-2e8d6f10/review.json` | 正确注销诊断：原47/47、独立9项全过，退出0，四个自有测试库清理 |
| `submitted-98fadc88/review.json` | workspace30/30，退出0，自有一个库清理 |

前两条在忽略的`target/review-round6-auth-finish/`，第三条在`target/review-round6-evidence/`。
startup/kill/guard可用同一QA的`--startup-only`、`--startup-only --startup-kill-path`、
`--guard-only`重现，不启动真实子进程/数据库/网络。原始日志私有，不提交凭据或生成环境。

最初额外的“错误响应最终端点”观察使用了worker返回的请求起始URL，无法定位隐式跳转后
的HTTPError端点，统筹不采纳它为产品失败；已修观察方式，保留旧中间结果ecdc0b0e取证，
以最终2e8d6f10的403/401/行数不变及同UUID检查为准。没有改写失败结果或伪造通过。

A批仍需按`docs/coordination/workers/R6E-W2-A-FIXES.md`关闭注销/完整断言和清理问题。
继续原W2、原分支，不新增worker；额外交付的E2/E3/E5基础证据保留，不重复派已过用例。
之后B只补E3来源限制等未决项，C补有数据迁移/E4余项。root、集群写、真实DB/账号/已有
Keycloak/网关/NFS/配额/部署切流均未执行；4190保留，尚未正式接线。
