# R5 共同版本：本机集成验收通过，进入网页联合验收

日期：2026-11-14（新加坡时间）。已直接读取 W1/W2/W4 的 R5J 报告并合成五个提交，产品合成点 **`287a685`**，分支 `integration/review-round5`；W3 沿用已通过的修订。追加本报告、联调工具与预览说明后定位 **`coordination-round5-integrated-v1`**。main/原 worker 分支保留，未部署或修改现网。

**结论只覆盖本机真实 Lab 服务/隔离数据库/实际网页客户端，不等于真实官方 Coder、集群、终端/IDE、NFS/NAS 或硬配额验收通过。** 统筹只合成、复验和指导，产品修复由 worker 完成。本轮不需要重新派发后端修复任务，下一步与用户验收中文网页。

## 收件与关闭事项

| Worker | 原提交 | 统筹复验 |
| --- | --- | --- |
| W1 | `fc1e486`、`67b028b` | 全局来源使用原始时间；健康资源200；`123456789n=124m`；物理卡与allocatable分开 |
| W2 | `edd1ba4` | 非法cursor→400；null/缺字段不再成为已知0；原鉴权/输入/依赖故障边界保持 |
| W4 | `f4ef09f`、`e9af83e` | “连接服务在线”术语；主站/应用域名与端口对齐；新增实际 LiveApi 测试 |

冻结 v1.1/v1.2 schema 与已验收 Runtime/Storage 协议均未改，模板未改，因此未重复运行无变更的 Terraform/Runtime/硬配额现场检查。

## 实际执行与结果

- 原 `run-r5-probes.py` **24项全部通过**，三个section退出0；执行完临时文件清理后才运行普通模块检查。
- `policy-r5f-boundaries_test.go.txt` 三个结构子场景通过：null容量CPU、空allocated对象、null卡数均拒绝，不补0；临时文件已删除。
- Lab Resources `go test -count=1 ./...`、`go vet ./...` 退出0。
- Lab Policy 使用原回环PG的独立随机schema，全模块 test/vet 退出0，含helper/策略/HTTP/存储与Coder适配。
- Portal `npm run check` 退出0：两份契约/fixture、类型、**44项常规测试**及构建通过。该命令中的17个live测试按默认跳过，随后单独显式运行如下。

### 同一源码版本的真实跨服务

`python3 scripts/review/r5-cross-service.py` 首次对本轮合成点执行退出0。真实组件为 Lab Resources、Lab Policy生产构造器、coderaccess、隔离PG、实际 LiveApi；仅最上游 Kubernetes/遥测与Coder HTTP模拟。资源200、本人列表200、六连接200、跨owner404、匿名401、非法cursor400、同一工作区停止后ready=0、部分来源故障保守返回200均符合预期。正常源不再503，CPU解析不再unknown；成功响应按冻结schema/format校验通过。

为补齐 worker 待执行的网页测试，统筹仅扩展**验收脚手架**：加入三类模拟会话、独立stopped/foreign工作区fixture、随机测试库中显式配置的三个资源池、精确Origin，以及 `--portal-tests`/`--serve`。没有修改产品逻辑或现网数据。

当前运行 `python3 scripts/review/r5-cross-service.py --portal-tests --serve --port 4190`，结果所有校验通过后保持评审服务：

| 实际网页测试 | 结果 |
| --- | --- |
| `live-api.integration.test.ts`：提交/重复提交/审批/读回/撤回拒绝/撤销/独立管理员/升等级/自审批拒绝 | **9/9通过** |
| `live-resources.integration.test.ts`：健康资源/本人列表/六连接/域名/跨用户/非法cursor/失效会话/stopped | **8/8通过** |
| 同一v1.2文件，GPU遥测故障场景 | **8/8通过**，实际执行部分故障分支 |

这是17个不同live测试、共25次执行。为防止条件性早退掩盖测试，foreign/stopped UUID都显式提供；健康时部分故障断言会早退，其故障分支在第二轮实际执行。同一工作区running→stopped的变化另由跨服务harness执行，不只依赖独立stopped样例。

初次新增v1.1测试时评审库未配置资源池，出现1个fixture准备失败；补齐**仅该随机库**的资源池数据后，9项重跑通过，没有放宽测试或修改服务默认配置。测试脚本的参数变量冲突也已纠正，不计为产品缺陷。4186/4187被占用，未关闭它们；改用空闲4190。

产物：`target/review-round5/cross-service/results.json`、`portal-v11.log`、`portal-v12-healthy.log`、`portal-v12-degraded.log`、三个成功响应JSON与服务日志。均在忽略目录，不提交测试数据库/构建产物/凭据。

## 中文评审入口与浏览器检查

本轮统一4190，4185旧演示保留。4190使用实际API/独立PG，可真实操作测试申请审批；**账号、节点、GPU遥测和Coder工作区均为评审数据**。当前只模拟一个两卡计算节点，不是现有两计算节点的现场盘点。

公开连接目标特意使用 `coder.review.invalid` / `*.apps.review.invalid`，避免评审按钮误开现网站点；按钮状态可验收，PTY/IDE实连不能在此验证。预览不运行真实Runtime/StorageRunner，不能把Home排队/卷状态当成真实开通。

独立浏览器新页面检查：1440px资源页展开逐卡、390px工作区页展开六连接；lang=zh-CN、title=实验室门户、mode=live、评审横幅可见，无body水平溢出；正确出现实际API返回的 `compute-review-01`、Tesla-T4和“连接服务在线”，旧Agent术语消失，连接链接仅指向review.invalid。

浏览器位于另一端时通过CDP转发当前新页面的回环请求和固定模拟会话，不影响其他标签；**不据此声称用户的SSH转发已配置**。标准网关的member/admin/advanced登录别名另用实际CookieJar验证：别名被移除、跳转live、/me为200、管理员与等级符合预期。截图/DOM：`target/review-round5/joint-*.png`、`joint-browser.json`。

## 后续边界

1. 用户按 [预览说明](../coordination/PORTAL-PREVIEW.md) 看页面，重点看硬件信息、分配/实际用量、中文文案与六连接状态。界面微调集中记录 [R5网页验收意见](../coordination/PORTAL-REVIEW-R5.md)，再给W4，不重新派发已通过的后台修复。
2. 部署前仍需准备固定官方产物/helper包、镜像digest、最小RBAC/真实API egress、TLS/CA/DNS/wildcard、配置/备份/回滚清单；当前清单占位值不能直接apply。
3. 真实节点/Pod/Metrics/collector（含异常设备/样本完整性）与资源对账、真实官方会话及owner隔离、PTY、Jupyter内核WebSocket及重启后保存、浏览器/桌面VS Code、SSH/端口预览都留给现场联合验收。
4. NAS未到货，临时NFS与真实硬配额、迁移/恢复也不能由本轮HTTP测试替代。root、宿主机、集群写、现网数据库/网关/证书均未执行。
