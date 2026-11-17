# 最小 CPU 试点执行顺序（R13）

只准备，不执行。所有步骤都要在联合窗口由用户/统筹确认；缺 digest/Secret/真实输入即停。

## 前置输入

| 输入 | 来源 | 状态 |
| --- | --- | --- |
| 两个已核验 Coder UUID | `ef9e04e7-5ecd-4248-8d0f-00eaf4a11286`、`913005cc-de2e-4ecc-a987-8dd770bcaf98` | 已核验（脱敏快照） |
| CPU 镜像 `workspace-cpu-vscode-web@sha256:8b4e536d…` | 两计算节点 cache | 记录已核验；未导入 |
| JupyterLab 镜像 `workspace-jupyterlab@sha256:78d108b3…` | 两节点 cache | 同上（独立模板） |
| 运行包 `/data/lab-candidate-r8/runtime-pack` | terraform 1.x + helper + coder/kubernetes/external provider | 存在、只读 |
| 平台锁记录 | `deploy/coder-pilot/workspace/.terraform.lock.hcl`（linux_amd64，本地 mirror 生成） | 已更新 |
| Admin token / Org ID / 模板 UUID | 现场 | **阻塞**，不进 Git |
| 用户预算 24 vCPU / 64 GiB / 3 workspace / 100 GiB Home | 用户已编辑的 DB | **不重放零额度 seed** |

## 顺序

1. **Namespace 与准入**（`namespace-scope.yaml` + admission）：创建两个 `coder-u-<uuid>`，
   标签 `managed-by=lab-runtime`、`owner-id=<uuid>`。ResourceQuota 计算为 0，但保留
   `persistentvolumeclaims: 1` 与 `requests.storage: 100Gi`，否则 Home 会被配额阻止；
   这只是命名空间安全额度，与用户 DB 预算（24/64/100）是两回事。
2. **Runtime 准入**（fail-closed，仅两 UUID）：`render-pilot --stage admission --tls-dir <阶段A同一目录>`
   → 校验 → apply。确认 3 个 webhook 的 caBundle 与运行中的 Secret 同源。
3. **额度投影先于发布/创建**：Runtime 按 Policy 有效授权投影并核对计算 quota
   （24 vCPU / 64 GiB / 100 GiB 与 Grant），确认允许目标后才进入模板发布与创建；不把 DB 预算
   复制成授权，也不在 Pod 建好后再从 0 激活。
4. **Home**：W1 存储执行器为新 UUID 建 Home（硬配额 100 GiB、Retain），不复制旧
   `personal_homes` UUID/PVC/provisioner 凭据。Home Ready 前不发布模板。
5. **模板登记（显式模式）**：`--mode free-gate` 或 `--mode acl`（真实 https 必须显式选择）。
   - `acl`：发布前先查 `/entitlements`；`template_rbac` 未授权则 **blocked、不写任何模板**；
     授权时用官方 `PATCH /api/v2/templates/{id}/acl`（`user_perms/group_perms`）并 `GET` 读回
     两个 UUID 均为 `use`、无额外用户/组。
   - `free-gate`（当前 v2.38.7 免费版）：模板可能对组织成员可见；未经批准的账号即使提交
     Coder build，也必须在 **Policy gate** 阶段被拒，不产生 Pod/资源。两账号“独享模板 ACL”
     与免费模式不同，输出不得混称。
   两种模式都用 `--ca-file <ca.pem>`、`--joint-inputs <joint.yaml>`；变量来自
   `profiles/cpu-small.tfvars`（2 vCPU/4 GiB/0 GPU、Scratch 关闭、不挂公共卷）。发布结果
   （template ID/version ID/mode/owners）写入 gate 登记输出，供 Policy owner/template/version
   白名单接线。
6. **一次 CPU 创建/停止/重建**：成员创建一次，确认 Pod Running、账本 COMMITTED；
   停止并确认 `released=true`；用**同一 Home** 重建，检查文件保留。
7. **终端/IDE**：浏览器终端输入/缩放/重连；VS Code Web 打开 Home；JupyterLab 用独立模板另行验证。
## 阻塞与失败即停

- 镜像未导入 / digest 与 cache 不符 → 停；
- Home 未 Ready 或 enforcer=unknown → 不发布模板；
- admission 未生效或 caBundle 与 Secret 不同源 → 停；
- 成员 ACL 不是恰好这两个 UUID → 停；
- 任何 apply 失败 → 按回滚执行。
- 候选主域名 `coder-candidate.lab.internal` 已可用；`*.apps.…` 的 IDE 通配 DNS/TLS 仍待现场验证，
  在真实终端/IDE 步骤前确认。`coder-ca` ConfigMap 只在提供公开 CA（`coder_ca_pem`）时创建，
  私钥永不进入模板。

## 回滚（保数据）

```sh
# 1) 冻结创建者，保留 Runtime/Policy 观察
kubectl -n lab-coder-official scale deployment/coder --replicas=0
# 2) 删除本试点模板版本/模板（官方 API），不删 Home/PVC
# 3) 按 owner 删除工作负载并等待 released=true
# 4) 保留两个 Namespace、Home PVC/PV、数据库预算与账本；不删目录、不关准入
```

旧 Coder/门户/4190 不恢复；旧个人数据只读保留。
