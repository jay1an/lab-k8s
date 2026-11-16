# W3 R8J：有效准入覆盖与平台合流清单

状态（2026-11-16）：**准备完成，未执行任何集群写。** 继续 `worker/w3-round6-joint`。

| 项目 | 值 |
| --- | --- |
| 分支/工作树 | `worker/w3-round6-joint` / `/home/jay1an/coder/worktrees/w3-round6-joint` |
| 消费的 W1 | `b9e62f5`、`1ba6706`（W1-R8 产物/库/Home 准备） |
| 消费的 W2 | `e672b4c`、`6b3d0f8`（合成至 `c3be3b9`、`e033552`；W2-R8 身份/Policy） |
| 消费的 W4 | `e90d51b`、`ba58a76`（合成至 `6169020`、`f0602b0`；W4-R8 公开退出/路由） |
| 修改/新增 | `deploy/lab-runtime/{pilot_bundle_lib.py,render-pilot.sh,validate-pilot-bundle.sh,check-rollback-order.sh,certs/secret.sh}`、`deploy/coder-candidate/{platform/,network/}`、`deploy/coder-candidate/JOINT-OPS-R8.md` |
| 报告 | 本文件 |

## 1. 准入覆盖：冻结语义 + 一对一绑定

新增 `pilot_bundle_lib.py`，**renderer 自检与外部 validator 共用同一份规则**，校验对象就是
即将 apply 的同一文件。

- 3 个 webhook 的 `apiGroups/apiVersions/operations/resources/scope` 被冻结：
  `workspaces` 必须含 pods、apps 四类工作负载、batch/jobs；`binding` 必须含 `pods/binding`
  与 `apps/*/scale`；`ephemeral` 必须含 `pods/ephemeralcontainers`；
- 同时冻结 `clientConfig.service`（name/namespace/path/port）、`admissionReviewVersions: ["v1"]`、
  `sideEffects: None`、`matchPolicy: Equivalent`、`timeoutSeconds: 5`、`failurePolicy: Fail`；
- 2 个 binding 必须**一对一**：名字固定、`policyName` 分别是 pod/workload、`validationActions: [Deny]`；
  两个 binding 都指向 pod 策略会被拒绝；
- 选择器仍要求 `managed-by` + 恰好一个 `owner-id In [同一对 UUID v4]`。

中央 `r8f-readiness-probes.py` 的两个 W3 反例已本地复现并拒绝：

```text
两个 binding 都指向 lab-runtime-static-pod        exit 1
三个 webhook 的 resources 改成 configmaps          exit 1
（附加）webhook service 改成 lab-policy 命名空间    exit 1
```

## 2. 分阶段全平台文件清单与渲染器

新增 `deploy/coder-candidate/platform/render-platform.sh` + `sources.yaml`：

- **阶段 A**（无需身份/模板）：W1 的 PG/卷（`deploy/platform/new-pilot/`）、W2 的 Policy 渲染产物与
  IdP、W4 的 Portal、W3 的 Runtime base 与 Coder 候选；输出 `stage-A.yaml` 与 `PLAN.json`；
- **阶段 C**：admission（需要两个真实 UUID）与 W1 的 Home 输入（`home-plan.json`）；
- 缺任一来源、缺 kind、缺 TLS/policy-token Secret、缺 digest/provenance、缺 UUID → 写入
  `PLAN.json` 的 blockers 并 **exit 1，不留下 apply 文件**；
- TLS Secret 顺序落到文件：`certs/secret.sh` 生成 `lab-runtime-webhook-tls`，渲染器强制它出现在
  Runtime Deployment 之前；W2 的 `lab-runtime-policy-token` Secret 同样在阶段 A 就要求存在，
  不再拖到 C 阶段；
- 身份未知不妨碍阶段 A：`--stage A` 不需要 UUID，也不会生成任何准入对象。

实测（合成 stub，仅验证渲染器行为，非现场输入）：无 policy-token Secret → exit 1；
补齐后 `stage-A.yaml` 24 objects、`PLAN.json` 无 blocker。

## 3. 入口与网络（实际文件，不是只写报告）

- `deploy/coder-candidate/network/nodeport-coder.yaml`：Coder Service 的 NodePort 30080 覆盖层
  （base 仍是 ClusterIP，避免误公开）；
- `network/caddy-routes.caddyfile`：Coder 主站与 `*.apps` 通配（保留 WebSocket/Cookie）、
  Portal `/lab/` 与退出页、Lab 公开 API → Policy 30082、IdP issuer 30083；
  **IdP 只放通 `/realms/*/protocol/openid-connect/*`、`/realms/*/login-actions/*`、`/resources/*`，
  其它（含 `/admin/*`）403**；
- `network/policy-public-nodeport.patch.yaml`：**交 W2 的提案**（Policy Service 30082 +
  仅允许 host/节点 CIDR 访问 8099），W3 未改 `deploy/lab-policy`；
- 直连 NodePort 仍可能绕过 Caddy，因此 IdP 管理面必须由“不发布 admin 端口 + 节点防火墙”共同约束，
  文档已写明；内部 8100 不发布。

## 4. 回滚：默认保留准入与数据

`JOINT-OPS-R8.md` §7 改为默认保留 webhook/VAP：

1. 记录账本/受管负载快照（只读）；
2. 冻结 Coder 与 Runtime（scale 0）；
3. **等待 Pod 真正删除**（`wait --for=delete pod`），不是看 scale 返回；
4. 检查 `rs,sts,ds,job` 是否还有 `coder-u-*` 创建者；
5. 需要停计算时按可信 owner 白名单逐个处理，等 W2 的 `released=true` 再确认退账；
6. 最后才停 Service/NetworkPolicy/ConfigMap/SA，准入保持在线。

完全拆准入另列 §7.1 的五项前置证明（无运行创建者、无控制器、无待处理请求、账本快照、复核为空）。
`check-rollback-order.sh` 静态强制该顺序；删除 freece 步骤或把删除移出 §7.1 都会 exit 1。

## 5. 已执行检查

```text
render-pilot --stage base/admission/full            exit 0（11/5/16 objects）
validate-pilot-bundle 三阶段                          bundle OK
两 binding 同指 pod / resources→configmaps / service 漂移   exit 1（拒绝）
0/1/3/重复/非法 UUID                                exit 1
平台 stage A（缺 W1/W2/W4 输入）                      exit 1，无 apply 文件，PLAN.json 列 blockers
平台 stage A（stub 齐全）                             exit 0，24 objects
平台 stage A（缺 policy-token Secret）                exit 1
check-rollback-order                                 OK；删 freeze 后 exit 1
lab-runtime go vet + test                            ok（规则未改）
```

## 6. 操作员执行顺序（详见 JOINT-OPS-R8）

0. 本地生成 webhook TLS 证书与 Secret；
1. `render-platform --stage A` → apply TLS Secret → apply `stage-A.yaml`（PG/Policy/IdP/Portal/Runtime/Coder）；
2. 建两名测试身份，取真实 Coder UUID（不要求等于 IdP `sub`）；
3. `render-platform --stage C --owner-uuid …` → 校验后 apply admission；
4. Runtime 为两 UUID 建 Namespace/零额度/Home；Home Ready 后才激活额度；
5. 发布受控模板 → CPU 创建/拒绝/停止；再批准单卡 GPU。

## 7. 未执行与阻塞

未执行：apply/server dry-run、镜像导入、数据库创建/恢复、NFS/配额、DNS/TLS/Caddy 写、真实账号/工作区、
终端与 IDE 实连。

阻塞：W1 的 `deploy/platform/new-pilot/` 实际 PG/卷清单、Home 生成器输出与镜像 digest；
W2 的 Policy 渲染产物、IdP 部署、`lab-runtime-policy-token` Secret、受控模板 UUID；
W4 的 `deploy/lab-portal-candidate/k8s` 最终清单；operator 的证书/DNS/Caddy。

最终 bundle 需在统筹冻结的共同 ref 上重渲染；本报告不声称已部署或已通过现场验收。
