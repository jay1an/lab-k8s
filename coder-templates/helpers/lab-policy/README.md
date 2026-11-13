# Lab policy template helper

受控模板在 `plan/apply` 前调用 Lab API 的内部准入接口，为本次 build 预留容量。
**不修改 Coder 源码**，也不依赖工作区里的自定义标签。

## 为什么可信

- `CODER_WORKSPACE_ID`、`CODER_WORKSPACE_BUILD_ID` 由 Coder 服务端注入 Terraform 进程
  （`provisioner/terraform/provision.go:373,379`），用户无法通过参数覆盖。
- Lab API 再用**自己的**服务账号调用官方 API 核对 build→workspace→owner→template version，
  并从 `GET /api/v2/workspacebuilds/{build}/parameters` 重算规格。helper 自报的规格不采信。
- admission 失败 → helper 退出非 0 → Terraform apply 失败 → build 失败。不存在“先建后补”。

## 接线

1. 模板镜像内安装 `lab-policy-helper`（`cmd/lab-policy-helper` 构建的 linux/amd64 产物）。
2. 在 Coder 的 provisioner 环境注入：
   - `LAB_POLICY_INTERNAL_URL`（内部监听地址，只有 provisioner 网络可达）
   - `LAB_POLICY_PROVISIONER_TOKEN`（provisioner 角色，24+ 字节）
3. 模板 `main.tf` 引入本目录的 `module.tf` 片段（或复制 `data "external"` 块）。
4. token 只放在 Coder 的 Secret/环境变量里，**不要**放进模板参数、`coder_parameter`、
   workspace env 或 outputs。

## 覆盖范围

| 构建 | 是否调用 |
| --- | --- |
| Create / Start / Restart / Update | 是（每次 build 都执行 Terraform） |
| 原生 UI / `coder` CLI / 直接 REST | 是（都生成 build） |
| autostart | 是 |
| Stop / Delete | 否（释放容量不应被额度阻止） |
| 直接 `kubectl apply` | 不经过 helper，由 W3 admission 用 binding 拒绝 |

## 失败语义

| 情况 | 结果 |
| --- | --- |
| Lab API 不可达 / 超时 | apply 失败，工作区不创建 |
| `APPROVAL_REQUIRED` / `QUOTA_EXCEEDED` / `HOME_NOT_READY` | apply 失败，错误信息带 code |
| 同一次 build 重试 | build_intent 由 build_id 派生，返回同一预留 |
| 预留后 apply 失败 | 预留 600s 后清扫，不长期占用额度 |

## 未执行

未在真实 Coder 模板上运行：需要候选 Coder 环境与 provisioner 镜像，属于联合验收。
本地可用 `services/lab-policy` 的内部监听 + 伪造的 `CODER_*` 环境变量做 HTTP 级验证。
