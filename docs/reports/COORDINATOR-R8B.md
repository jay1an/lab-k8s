# R8B 统筹验收通过：冻结代码，进入发布制品准备

日期：2026-11-16（新加坡）。中央分支 `integration/review-round6-closeout`。
产品修订合成点 `9d26f66`，含 worker 报告的点 `1d8dbd3`；完整协调快照定位
`coordination-round8-code-accepted-v1`。这是**已验收源码基线**，不是已部署/已验收真实集群。

| 原提交 | 中央提交 | 内容 |
| --- | --- | --- |
| ba9a829 | 9d26f66 | 三项最终清单修复 |
| ca8bd19 | 1d8dbd3 | W3-R8B 报告 |

## 独立复验结果

| 检查 | 结果 | 本机证据（target，未入 Git） |
| --- | --- | --- |
| 执行/管理客户端/来源/官方OIDC/TLS回归 | **11/11** | review-round8p/execution-4f43354f/review.json |
| 最终清单三项 + 完整合成输入正例 | **4通过、0失败、1待现场** | review-round8x/joint-75b9a14c/review.json |
| full先成功→缺TLS失败无残留、旧绿色PLAN删除 | **通过** | review-round8b/closure-2a741f6e/review.json |
| 三个变更文件SHA256对照worker报告 | **全部一致** | 本轮sha256sum |
| 回滚顺序、diff格式 | **通过** | 本轮运行 |

确认关闭：已有Secret证据的显式引用key需要匹配；bad sources后旧stage-A和旧PLAN均删除；
最终Policy Pod标签匹配的规则只允许10.0.0.179/32→8099，未额外开放8100或整段LAN。
阶段C操作文档复用阶段A的同一tls-dir；full渲染失败也不会残留之前的pilot-bundle.yaml。

本轮直接运行中央共同版本，未照抄worker结论。合成镜像/Secret证据/TLS只用于正负对照，
没有将其改称真实部署输入。此前18/18跨组件与21/21输入检查保留为已过基线，不重复未改动
的Go/前端/浏览器全套。W4的真实浏览器身份/退出12项仍按既有已过记录。

HTTPS issuer的DNS、CA信任、同节点例外、CNI/NAT真实路径继续留联合现场验证，**不是
本轮失败项，也没有被标为真实连通已通过**。

## 阶段结论

原W1/W2指定主流程/W3/W4的本轮代码修订关闭，不再发旧修复任务。源码冻结到上述tag；
后续若改功能或权限规则，须另记变更和针对性复验，不能默默替换冻结版本。

下一步仅由**原W1**按 [R9发布包提示词](../coordination/workers/R9-W1-release-pack.md)
准备最终制品和可审阅的联合执行材料。不新增worker；W2/W3/W4暂不派工。这是发布准备，
不是再重做R6/R7/R8或已经批准现场部署。

## 当前仍缺的真实输入

- 官方镜像与自有Policy/Runtime/Resources/Portal的实际制品、来源、摘要和可导入包。已有
  文件SHA或旧manifest不等于本次OCI镜像摘要；当前PATH没有发现docker/podman/buildctl/
  nerdctl/skopeo/umoci，缺构建条件应交完整上下文及最后准确命令。
- 新候选PG/IdP初始化、各角色Secret与精确RO token的私有生成/投影材料。默认从实际共同
  checkout导出；W2可选--source-root不在本次默认路径验收范围，不用于发布冒充来源。
- 真实候选DNS/TLS/Caddy、防NodePort绕过的约束、网关NAT后实际源地址，以及Coder到
  HTTPS issuer的真实信任/连通验证。
- 两名新测试身份实际Coder UUID、注册表读回UID/project、Home硬限额/Retain卷、有限准入
  与初始零额度。先CPU创建/拒绝/停止，再批准一张T4；三方核对Pod/Quota/账本。

这些是下一阶段实际材料与联合验收，不以示例UUID、合成证据或空摘要顶替。NAS到货前按
既定临时NFS方案准备，真实目录/注册表/硬配额仍留用户与统筹现场窗口。

本轮未做root/sudo、集群写/server dry-run、真实库/账号/NFS/配额、镜像导入或正式网关变更。
旧服务继续退役保数据。原4320身份候选本轮探测200，handoff未改，仍到
**2026-11-16 21:26:39 SGT** 自动结束；不把临时身份预览当持久集群服务。
