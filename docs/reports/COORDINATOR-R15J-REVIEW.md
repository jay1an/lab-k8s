# R15J：W2/W3报告复查与下一轮分工

2026-11-18。用户要求先读取报告、说明剩余工作和派工顺序；本轮仅合流本机QA、独立目标测试及候选只读核对，没有部署新代码、导入镜像、现场库写或root操作。

## 已交付与独立复测

- W2 R15G `f062e14` 与R15H `20898b4/7f99fad/739c61e` 等已合中央QA（报告同步）。独立随机PG跑原串行/并发申请回放、模板关联、R15H HTTP及store目标用例 **7/7**，无skip，库已DROP。原功能保留，不要求重做旧身份/存储矩阵。
- W3 `f0812fd/0507a26→64c5b19/69ae94d` 已合QA。模板去掉两条冗余控制节点排除，原compute/amd64/hostname限制保留；3项affinity/无对象扫描目标Go测试独立通过。无Pod路径目前只计数，**没有调用W2的新释放接口**，也仅LIST Deployment，不能宣称控制器/Job完整空列表。
- W1最新a3d8c6a和W1-R15G：Node24/基础OCI已就绪，Agent闭包下载未完，没有cpu-dev OCI或启动smoke；需继续完成，不用重新设计。
- W4最新4b2f595/b22deab和W4-R15G：统一PortalApi、环境版本管理、详情/交付筛选已交源码；尚未由统筹合流/真实浏览器验收，GPU表单明确没接。先由统筹验收现有交付，不直接重派同一管理页任务。

## W2仍缺真实协议兼容

用既有服务只读凭据核对候选官方Coder，未改任何数据：

| 官方请求/字段 | 真实值 | 当前实现的影响 |
| --- | --- | --- |
| 已删除workspace普通GET | 410 | 新退账入口调用普通Workspace()后503，无法恢复现场记录 |
| 同ID `?include_deleted=true` | 200，同一owner，latest build是delete/deleted | 可用于严格历史/终止核验；不能把任意404/410当成功 |
| stop build | 顶层status=stopped，transition=stop，job.status=succeeded | `build.Status==succeeded`混用了两种状态 |
| delete build | 顶层status=deleted，transition=delete，job.status=succeeded | 同上；原reservation仍引用更早的start build |

中央新增 `services/lab-policy/internal/httpapi/coordinator_r15h_review_test.go`，通过真实HTTP客户端形状和随机PG验证，**1场景通过、3场景失败**：

1. 已删除的failed实例，有可信历史读取可用，当前503（期望恢复后200）。
2. 原start已成功、后来官方stop成功，当前409（期望经完整证据验证后200）。
3. 仍运行即使带终止提示继续409，保持通过。
4. 省略controllers/jobs查询列表仍200退账，应该400；不能把没查询当空列表。

`workspace_terminated`提示不能代替Policy独立读官方最新终止状态；Runtime只负责Kube列表证据，不能为此新增Coder管理凭据。测试日志 `target/review-r15h-handoff/central-official-shapes.log`，原目标通过日志同目录；各次独立测试库均已DROP。上述失败尚未修复，所以本批不是整体部署通过。

## 当前应派给谁

**现在同步发送W1/W2/W3，复用原worker；W4暂不重派。** 具体可转发文件见 [ROUND15J](../coordination/workers/ROUND15J.md)。

- W1：完成真实cpu-dev OCI与必要smoke；独立进行，当前CPU试点不等新镜像。
- W2：先修上面三项实际协议缺口，交最小稳定契约和样例；然后继续可执行GPU型号申请/审批/Grant/binding/Decision链，不再等W1完整镜像或真实A100才做逻辑。
- W3：现有释放契约已在共同基线，立即做客户端/完整受管对象扫描/实例证据与实际API调用；最终确认等W2修订，但不必等其GPU模块。已过的导入/affinity小修关闭。
- W4：统筹先验收已交页面。W2交GPU可执行契约后，再做型号/显存/卡数表单和审批展示，可与W3 GPU消费并行，不等W1下载完成。

## 之后由统筹完成

先W2/W3真实组件联合测试→合成需要更新的Policy/Runtime操作包→联合执行必要导入→正常回收现场旧预留→更新现有CPU模板活动版本/开放CPU→合法Pod、Home读写、停止退账/重建删除保文件与越额越权→终端和IDE。GPU随后先做真实T4，3090/4090/A100仅有相应硬件后才宣称实测分配。

现场此前暂停状态保持：CPU pool关闭，已删除失败工作区无Pod，旧2CPU/4GiB/1workspace预留未被手工清零。Home各100GiB、账号/预算/个人文件/NFS/网关保留；本轮不以报告已完成代替实际上线。
