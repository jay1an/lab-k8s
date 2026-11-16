# W3 R8F：可校验的准入部署包与保数据回滚

状态（2026-11-16）：**准备完成，未执行任何集群写。** 继续 `worker/w3-round6-joint`，未新开分支。

| 项目 | 值 |
| --- | --- |
| 分支 | `worker/w3-round6-joint` |
| 工作树 | `/home/jay1an/coder/worktrees/w3-round6-joint` |
| 消费版本 | W1 `b9e62f5`/`1ba6706`（W1-R8）、W2 `e672b4c`/`6b3d0f8`→`c3be3b9`/`e033552`（W2-R8）、W4 `e90d51b`/`ba58a76`→`6169020`/`f0602b0`（W4-R8）、`contracts/R4-EVIDENCE.md` |
| 修改 | `deploy/lab-runtime/{render-pilot.sh,validate-pilot-bundle.sh,check-pilot-invariants.sh,check-rollback-order.sh}`、`deploy/coder-candidate/JOINT-OPS-R8.md` |
| 报告 | 本文件 |

## 1. 准入范围：恰好两名已核验身份

`render-pilot.sh` 现在：

- **恰好两个不同的规范 UUID v4**（version=4、variant 8/9/a/b、非全零）；0/1/3 个、重复、非 v4、非法一律拒绝；
- 分三个阶段输出，避免“先 apply 未限 owner 的 base 再覆盖”：
  - `--stage base`：Runtime 对象，**不含任何准入对象**（身份未产生时可用）；
  - `--stage admission`：1 个 ValidatingWebhookConfiguration（3 个 webhook 条目）+ 2 个 VAP + 2 个 binding；
  - `--stage full`：base + admission 的单一 bundle。
- 渲染后立即**自检刚写出的文件**（即待 apply 对象），失败则删除该文件，不留下半套配置。

选择器固定为：

```
matchLabels:      lab.example/managed-by: lab-runtime
matchExpressions: [ {key: lab.example/owner-id, operator: In, values: [uuid1, uuid2]} ]
```

## 2. 实际待 apply 文件的校验（`validate-pilot-bundle.sh`）

对同一份文件校验：1 个 webhook 配置且恰好 3 个条目、名称集合固定；恰好 2 个 VAP（名称固定）；
恰好 2 个 binding（`policyName` 指向真实策略、`validationActions: [Deny]`）；每个选择器必须
`managed-by` + 恰好一个 `owner-id In [同一对 UUID]`；所有 `failurePolicy: Fail`；VAP 必须有
validations；`base` 阶段必须**不含**任何准入对象。

反例实测（全部 exit 1）：

| 反例 | 结果 |
| --- | --- |
| 少一个 webhook 条目 | 拒绝 |
| `owner-id Exists` | 拒绝 |
| `owner-id NotIn` | 拒绝 |
| VAP 全空 | 拒绝 |
| bundle 里塞 scope 后的完整对象但按 base 校验 | 拒绝 |
| 选择器换成第三个 UUID | 拒绝 |
| 0/1/3/重复/非法 UUID | 拒绝 |

## 3. 基础阶段不依赖身份/模板

`--stage base` 先行：11 个 Runtime 对象（含 NetworkPolicy/PDB，无准入），离线可用；
`check-pilot-invariants.sh --bundle` 断言：无准入对象、ClusterRole 无通配 verbs、
provisioner 不能改 namespaces/quotas/rolebindings、Runtime Pod 非 root/只读根/无 hostPath/hostNetwork、
NetworkPolicy 与 PDB 存在。

## 4. 回滚顺序（先冻结创建者）

`JOINT-OPS-R8.md` §7 改为：记录受管 Pod/账本/卷 → **先 scale Coder 与 Runtime 到 0** →
确认无新创建 → 删除 webhook/VAP/binding → 最后删除 Runtime/Coder 工作负载。
`check-rollback-order.sh` 静态校验顺序，并拒绝含 `delete namespace`、`delete pvc` 的 runbook。
实测：当前 runbook `rollback order OK`；插入 `delete namespace` 后 exit 1。

## 5. 身份与账本口径修正

- 废止“Coder UUID 必须等于 IdP `sub`”的错误要求：两者由**官方 OIDC 账号关联**，
  Home/Namespace/额度**一律以 Coder UUID 为主键**。
- 零初始额度 → Home Ready + 准入生效 → 再按批准额度投影（与 W2 阶段一致）。
- 只有真实完整 LIST + W2 确认 `released=true` 才算退账；停止请求或未知状态不提前释放。

## 6. 入口与网络（无 ingress-nginx）

现场无 Ingress/IngressClass，host Caddy 配置普通用户不可读，且不能假设它能解析 ClusterIP。
方案改为 **NodePort + host Caddy 反代**：Coder 3000→30080（含 `*.apps` 通配与 WebSocket）、
Portal 8080→30081（`/lab/`、退出页/POST logout）、Policy public 8099→30082；
**不公开** 8100 与 IdP 管理面。NetworkPolicy 仅放通 host 源 `10.0.0.179/32` 到上述端口。
DNS/TLS/Caddy 的正式修改仍为 operator 最后步骤，worker 未执行。

旧平台（`lab-coder-pilot`、旧门户、遥测、4190）已按中央退役记录停运，数据卷与备份保留，
本文件不再写“保持运行”。

## 7. 已执行检查与退出码

```text
render-pilot --stage base                                  exit 0（11 objects）
render-pilot --stage admission（两个 UUID）                 exit 0（5 objects）
render-pilot --stage full                                  exit 0（16 objects）
render-pilot 0/1/3/重复/非法 UUID                           exit 1（全部拒绝）
validate-pilot-bundle base/admission/full                   bundle OK
validate-pilot-bundle 6 类反例                              exit 1（全部拒绝）
check-pilot-invariants --bundle base                        runtime invariants OK
check-rollback-order                                        rollback order OK；含 delete namespace 时 exit 1
services/lab-runtime go vet + go test                       ok（规则未改）
```

## 8. 未执行与阻塞

未执行：集群创建/修改/删除、server dry-run、镜像导入、数据库创建/恢复、NFS/配额写入、
DNS/TLS/Caddy 修改、候选部署、真实账号/工作区、终端与 IDE 实连。

阻塞（需 W1/W2/operator）：官方 Coder 镜像 digest 与导入；运行包 PVC（`lab-platform-runtime`，
含 helper/3 providers/可执行位）；候选 PG；IdP 候选与两名测试账号（真实 Coder UUID）；
Policy 渲染（8099/8100、分角色 token、`coder/3000`）；受控模板 UUID/版本；
TLS 证书、DNS 与 Caddy 路由。

## 9. 待统筹定版

最终 bundle 需在统筹合成的共同 ref 上重渲染并复核 W1/W2/W4 的文件版本一致；
本报告与 `JOINT-OPS-R8.md` 已给出阶段、验证与回滚，但**未部署、未通过现场验收**。
