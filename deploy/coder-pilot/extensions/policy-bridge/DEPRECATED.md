# 已停用：不要部署

第一轮的 Coder 源码 overlay 在本轮被 **ADR-002** 取代。它有两个已复现的问题：

1. 代理 `/api/v2/lab/platform` 时把 **所有** 路径（含 `/internal/v1`）转成服务签署请求，
   普通用户会话因此可以调用内部接口（统筹问题单 B02）。
2. 内部鉴权只检查“service 非空 + 共享签名”，没有按角色和对象范围限制。

第二轮起，Lab API 直接验证 Coder 会话，公共与内部监听分离，内部使用 Bearer + 角色。
新接线见 `coder-templates/helpers/lab-policy/` 与 `contracts/lab-platform.v1.1.*`。

本目录仅保留作第一轮评审与现网恢复资料，**不接入构建流水线，不得部署**。
