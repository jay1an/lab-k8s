# R38B · 修订合流与创建接口复核

中央复现版本 `75a0aad`，含 W2 `e9ad510/0c85742`、W3 `7278ac3/9c6a3f9`、W4 `e074ff7/d81f069`。按提交摘入，保留来源。复测在本机和隔离 PostgreSQL 进行。

| 检查 | 结果 |
| --- | --- |
| 三类模板 | Terraform 7/7，通过普通 CPU 成员、关闭高级模板和标准 GPU 测试。三个归档的顶层 profile 各自正确。离线 `validate`、递归格式和归档检查通过 |
| 门户 | 生产构建通过，131 通过 / 17 现场测试跳过。可用整卡 T4 在测试中可以选择 |
| 权限 | 原 R38/R37 定向用例 5/5。新旧授权范围有持久化字段 |
| 等级申请请求 | 仅提交 `pool/gpu_tier/duration_seconds/reason` 返回 400，要求 `cpu_millicores`。门户目前仍发送固定 1 vCPU、2 GiB |
| 创建参数 | 标准模板接受 `gpu-t4-pytorch-r33`，门户仍拼出 `cuda-dev@<环境版本 UUID>`。合成项中有明确环境参数也未被消费 |
| 环境和权限 | 无型号兼容声明的环境仍被名称兜底放行。Basic 成员无授权时，选完型号和环境仍可点创建，提示和按钮状态分离 |

证据在 `target/review-r38-coordinator/r38b-*`。门户三项独立检查见 `r38b-portal-probe.test.tsx` 和日志，申请检查见 `r38b_request_probe_test.go` 与隔离数据库日志。W3 模板通过本轮检查。W5 全流程使用后续修订合流版本，现场继续使用已发布的 R37。

## 同时发给 W2、W4

用中央 `75a0aad` 复现，保持各自原工作树。共用以下接口约定，W2 负责生成真实响应，W4 可先用该形状完成页面，最终消费 W2 的实际响应跑一次测试。已批准的环境仍由服务端和模板定义，硬件与权限使用现有检查。沿用 R37 GPU 试点范围和旧 CPU 入口，使用隔离数据和已有镜像。

发布环境版本保留现有 `version_id`，给创建页附服务端确认的 `creation_options`。每个选项包含 `pool`、`template_slug`、`gpu_type_ids`、`coder_environment_value`。这是同一环境版本与模板、型号的受信对应关系。标准既有样例如下。

```json
{"creation_options":[{"pool":"gpu-standard","template_slug":"lab-gpu-t4","gpu_type_ids":["tesla-t4-16gb"],"coder_environment_value":"gpu-t4-pytorch-r33"}]}
```

### W2 · 发布真实创建选项，接受纯 GPU 申请

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`。将创建选项接入已发布环境的 API 响应，优先复用现有环境目录或受信发布配置。选项绑定真实版本、已登记池和型号、W3 对应活动模板。修正 `contracts/r38/creation-options.example.json` 中按 UUID 拼接的环境样例。缺登记时输出空选项，现阶段高级无硬件。给 W4 提供隔离服务实际返回的样例。

等级申请接收等级、时长和用途，服务端生成单卡范围且无需 `spec`。明确保证整个请求/审批链只附加 GPU 授权，CPU/RAM 仍按账号额度在真正创建时判断。保留旧按型号请求和已有授权、停止回收语义。用无计算规格的正常请求通过 201，接着审批并验证范围、旧用例和已有容量数据。交提交号、测试命令和证据。

### W4 · 使用确切环境参数与统一资格判断

沿用 `/home/jay1an/coder/worktrees/w4-round6-joint`。直接消费创建选项，按池、型号过滤已发布环境。使用响应的模板 slug 和 `coder_environment_value` 构造 Coder 创建链接，T4 预填应为 `param.environment=gpu-t4-pytorch-r33`。缺声明时不给可点的创建入口，选型后无匹配环境要给出明确状态。授权判断覆盖已有长期资格、当前有效临时授权、计划中或到期，池卡和创建按钮采用同一口径。保留账号剩余额度提示与 Coder 的计算规格选择，等级申请只交池、时长和用途。

复用统筹三项失败检查，另核对已有资格可直接创建、切换型号后环境失效、申请错误提示和 CPU 路径。交独立提交、生产构建和使用 W2 响应的页面测试证据。W2 与 W4 各自开工，联调等 W2 给真实响应，W5 等下一次中央合流。
