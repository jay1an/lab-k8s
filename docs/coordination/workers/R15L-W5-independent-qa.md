# W5：实验室平台独立复测（新worker完整提示词）

你是新增的W5，负责独立复测和缺陷证据。统筹负责最后判断、合流和现场上线；用户与统筹负责真实网页和需要sudo的步骤。你不改产品、不修开发者代码、不部署，也不新增子worker或向其他任务自动发消息。

## 仓库与开始方式

- 与统筹同一服务器仓库：`/home/jay1an/coder/development`。在你自己的独立工作树/分支工作；沿用当前集成标签 **`coordination-round15k-qa-v1`**，不要在统筹或W1–W4工作树写入。
- 先读 `AGENTS.md`、`docs/reports/COORDINATOR-R15K.md`、`docs/coordination/QA-ROLE-R15L.md`，再读W1/W3的`R15K`报告。报告是待验证的交付说明，不是测试结论。
- 当前CPU共同基线已合W1 `83eef90→8be5c77`、W3 `834cb4b→543efb8`，以及已验证的W2 R15J退账后端。**尚未合入W2不完整的GPU实现**，不要为CPU验收自行合入。
- W2 GPU只读评审来源：`/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，提交`f8b4a53`、报告`docs/reports/W2-R15K.md`。可复制该ref的源码到自己拥有的临时目录检查，不修改原工作树。

## 当前真实状态（供识别边界，不允许去现场操作）

集群有control-01与两个T4计算节点，实际4张T4；NAS暂由control的/data承担，两名试点用户Home各100GiB已经READY。候选登录/中文门户已运行。上轮CPU试验创建出Deployment/RS，Pod因原生默认toleration被误拒；试验已停止删除，无工作区Pod，CPU新建暂停。两条未使用预留合计4CPU/8GiB/2workspace，等待修好后通过正常链释放。你不能清现场账本、改Home或创建真实用户/Pod来测试。

## 任务A：优先验CPU退账闭环

1. 编译**同一共同ref**的实际Policy二进制；使用当前源码的真实Runtime控制器→实际Policy进程/HTTP→你新建的随机PG。只有Coder/Kube协议是合成，不能把Policy换成永远返回released=true的假handler。
2. 复跑 `services/lab-runtime/internal/controller/coordinator_r15k_integration_test.go`（integration tag）五场景：已删除工作区退账；仍存在当前模板形状Deployment不退；第一次已经成功退账后第二个实例独立两次扫描再退；LIST失败不退；Coder 503后保留并恢复重试。看真实ledger/预留/audit，不只数请求。
3. 复跑 `internal/admission/coordinator_r15k_native_test.go`：Kubernetes默认not-ready/unreachable Exists+NoExecute+300秒通过；通配、控制面、其它effect、无限/过长仍拒。检查cheap/final一致，没关闭准入、没更换CA、没扩大受管owner。
4. 目标复测Policy的 `coordinator_r15h_review_test.go`：官方已删410/include_deleted、job.status与最新stop/delete、运行中终止提示拒绝、缺显式列表拒绝；保留正常已见Pod停止/对象UID/失败LIST保护。
5. 独立检查实例换代/重放、真实producer顶层及Pod模板标签、各controller/Job形状，至少选有意义的新边界；不为了找问题重写大批字面检查，也不修改现有测试期望迁就实现。

本机已有Go `/home/jay1an/coder/tools/go/bin/go`；设置`GOPROXY=off GOSUMDB=off`避免新下载。测试PG为127.0.0.1:55432、普通合成role `labpolicy`。每次使用自己新建的 `r15_review_<8hex>` 库并最终DROP；禁止按前缀扫删。`LAB_POLICY_TEST_DSN`必须显式指向自己的库，不能省略后把SKIP算PASS。

可复用的**非private合成测试工具源码**：`/home/jay1an/coder/development/target/review-r15k/dbsql.go`（限制回环/随机库），旧创建/删除库工具 `/home/jay1an/coder/development/target/review-r15/dbtool`。自行在匹配模块编译工具与Policy到自己的target，测试env为`LAB_R15K_POLICY_BIN`、`LAB_R15K_SQL_TOOL`、`LAB_POLICY_TEST_DSN`。这些是测试工具，不是现场配置。用finally回收所有进程/连接/数据库。

## 任务B：新工具镜像，只跑改动相关检查

- 实际新OCI `/home/jay1an/coder/target-r15k/cpu-dev.oci.tar`，不能用旧r15j镜像冒充新wrapper已验证。先读小index/manifest/config核对Linux amd64、入口/工具目录，**不重算整包SHA、不重下镜像**。
- 复核真实构建入口的闭包路径、pull返回ID和输出ref，不能选images表第一行代替本次镜像。必要时使用只属于自己的容器存储，禁止修改/清理共享镜像缓存；目标是能重建，不要求例行无变化大重建。
- 以实际workspace模板的启动命令/NSS setup、只读根、空可写Home和/tmp、UID10000/10001、无外网运行工具/venv；Claude/dsh失败不能吞。旧默认lab-workspace entrypoint并非通用shell入口，别因用错测试命令制造假缺陷。
- 测新Codex wrapper：有效/缺失/非法LAB_WORKSPACE_ID；同Home不同workspace的目录隔离；同实例锁竞争；0700权限；不放真实凭据/不调用模型。必要的合成配置可自建。**当前模板还未传LAB_WORKSPACE_ID**，记录为新镜像接入前需要W3消费的最小env，不将它误报为旧CPU缓存镜像的退账失败。
- 可参考现有 `scripts/review/r11-readonly-image.py` 普通用户Buildah/runc私有namespace运行方式；不调用sudo/宿主root、不创建privileged Pod、不用宿主containerd/socket绕过。若能力缺失如实未验证。不要把CLI --version通过等同模型登录、真实NFS并发或浏览器IDE已通过。

## 任务C：GPU仅独立评审，不阻塞CPU候选

读W2 `f8b4a53`和R15K报告，核对字段是否真正进入request/grant/reservation/binding/Decision，类型ID与硬件node label/显存规格如何对应，未知库存是否被拒。报告明确“每类型库存原子扣减/释放未完成”，必须列已知未完成，不能批准GPU上线。选择少量有意义的并发/反向场景在自己的合成库验证，不使用真实GPU/账号，不声称3090/4090/A100已实测。

CPU候选、镜像接入、GPU分别给结论，避免GPU计划项变成重复阻塞CPU的理由。可以先交任务A的短报告，再补B/C，不用等所有镜像检查才让统筹准备CPU更新。

## 权限、交付和停止条件

- 不使用kubectl或连接真实集群/真实DB；不读取kubeconfig、`.kube/`、`target/**/private`、真实Secret/浏览器账号/个人Home/NAS文件；不root、导入节点、改DNS/TLS/网关。
- 只新增自己的QA测试/复现脚本和报告，不改业务规则、原测试期望或别人的staging；不运行旧全套认证/整包校验。新的失败复现一次并给必要正对照，没新变化不反复刷同一批测试。
- `docs/reports/W5-R15L.md`包含：实际source ref、测试命令/退出码、PASS/FAIL/未验证、失败的预期/实际与最小复现、遗留由谁修；附自己的非敏感日志路径。只交结论与必要证据，不写长篇流水账。
- 发现真实缺陷，保留复现交统筹派原W1/W2/W3/W4修，自己不接管开发。前置缺失标未验证；进程/随机库清理失败明确报告，不能假绿。W5通过也不代表已部署或网页联合验收通过。
