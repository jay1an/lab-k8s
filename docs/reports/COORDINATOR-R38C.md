# R38C · 隔离联验交接

W5 固定验收基线 `a95b67f`，中央分支 `integration/review-round6-closeout`。已合入 W2 `dab1ca6/13975b1`、W4 `417ccfa/22b02ce` 和已验的 W3 修订。现场版本仍为 R37。

- 独立 PostgreSQL 目标测试 13 项通过，纯 GPU 申请不带 `spec` 返回 201，R37 单卡释放、最后一张卡并发和旧按型号申请通过。
- 门户 `npm run check` 通过，131 项通过、17 项现场测试跳过。独立页面验收 3/3，使用后端 `/environments` 的实际返回值和 W3 profile 核对，链接预填 `gpu-t4-pytorch-r33`。无授权 Basic 被禁用，有长期资格成员可以进入，未登记环境在创建选择中隐藏。
- 管理员新建环境版本接口返回 201，但丢弃提交的 `creation_options`。目前隔离联验通过服务的 store 登记合成版本后读取公开接口。旧授权还有一处源码回归，原先的型号严格相等规则在无型号的旧 Grant 分支仍缺失。两项由 W2 并行修正，修正后再进入现场发布验收。

统筹检查证据在 `target/review-r38-coordinator/r38c-*`。`r38c-catalog-response.json` 来自实际隔离 Policy HTTP 响应，镜像引用为合成目录数据，不用于拉取。

## 转发给 W5 · 开始隔离联验

在原验收环境使用 `a95b67f`，复用本机 Coder、Terraform、镜像缓存与独立 PostgreSQL。模板在 `deploy/candidate-artifacts/r38-gpu-tiers/`，用 `build_packages.py` 生成三个包。标准模板用 `lab-gpu-t4` slug、`tesla-t4-16gb` 和环境参数 `gpu-t4-pytorch-r33`。高级模板现无登记硬件且关闭，CPU 模板应支持普通 CPU 成员。当前目录样例见 `contracts/r38/creation-options.example.json`。

在隔离数据库用受信测试种子登记环境选项，读取实际 `/environments`，不要把假响应当成管理发布成功。走普通成员纯 GPU 申请 → 管理员审批 → 门户选型号和镜像 → Coder 预填 → 构建 → 停止后回收。记录哪些环节用官方 Coder，哪些用模拟容量或 Pod 观测。检查未知或无卡、无授权、额度上限、CPU 入口与历史工作区停止。可先跑这一轮，旧授权范围和管理员登记待 W2 修订后复测。报告 `docs/reports/W5-R38.md`，注明验收提交、每步命令及真实 GPU/现场待验证项。只操作隔离环境和自己建立的测试资源。

## 转发给 W2 · 补齐环境登记与旧授权校验

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，以中央 `a95b67f` 为复现版本。与 W5 并行。

- 正常管理员版本创建及发布流程须保存并校验 `creation_options`，或提供等效的受信发布入口。原管理员流程对样例返回 201，随后 `creation_options` 为空。用隔离测试覆盖写入、发布、成员读回四个字段、无登记版本和撤回场景。继续复用现有镜像和模板证据规则。证据与复现源为 `target/review-r38-coordinator/r38c-catalog-db.log` 和 `r38c_catalog_probe_test.go`。
- 恢复历史 Grant 原有范围。仅 `gpu_scope=tier` 进入本轮按等级授权分支，其它旧记录沿用 `6d3b588` 的 GPU 型号严格匹配和规格比较语义，保留正常历史停止回收。当前 `TestR38TierGrantAndTypeSpecificCompatibility` 的正例去掉了 `GPUScope: "tier"`，两个反例也交换了 `admitFull` 的工作区和模板参数，导致通过结果无法证明相应分支。修正用例，测试零 CPU/RAM 的新等级申请经过审批获得明确范围、旧授权保持原范围、超额与跨等级按预期原因拒绝。

交付提交号、隔离数据库测试和报告。真实部署、镜像发布、账号及工作区操作留给统筹联合窗口。
