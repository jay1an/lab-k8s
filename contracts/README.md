# 接口冻结状态

## 当前候选：v1.1（第二轮）

| 文件 | 内容 |
| --- | --- |
| `lab-platform.v1.1.openapi.yaml` | 27 路径 / 68 schema：公共业务接口（兼容 v1.0）+ 内部服务接口 |
| `lab-platform.v1.1-semantics.md` | 命名、鉴权与角色、可信绑定、状态机、迁移、B01/B02/B03/B05 回应 |
| `v1.1/samples/` | 共享完整样例：desired-state、admission 请求/响应、workspace admit、binding、storage task |
| `../docs/reports/W2-R2-trust-chain.md` | 不修改 Coder 源码的链路证明与源码行号 |

v1.0 文件保留作历史评审材料，不再是发布依据。

## 公共 / 内部边界

- 公共：`/api/v2/lab/platform/**`，只接受 Coder 会话，由独立网关路由到 Lab API。
- 内部：`/internal/v1/**`，独立监听，只接受 Bearer 服务令牌，按 `runtime|storage|provisioner`
  三种角色限制端点。**不经过浏览器、不共享签名、不提供万能 token。**

## 待统筹冻结的问题

1. 接受 `coder-u-<完整 UUID>` / `lab.example/owner-id` / `home-<uuid32>` 为唯一命名（ADR 已定）。
2. 接受内部接口用 Bearer + 角色，而不是 v1.0 的 HMAC 共享密钥。
3. 接受 `workspaces/admit` 的规格以官方参数接口重算为准，helper 自报值仅作对比。
4. `admission/decide` 的 `constraints` 是否需要 `priority_class` / 镜像白名单。
5. `runtime/observations` 单批 2000 条是否满足 W3 的对账频率。

冻结后 W1/W3/W4 以本目录文件与 Git ref 为准；在此之前不要把自己的草案当作协议。
