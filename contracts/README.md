# 接口冻结状态

本目录 v1.0 OpenAPI/semantics 是 W2 第一轮交付候选，尚未由统筹冻结，也未与 W1/W3 的实现接通。不要将文件中的 frozen 描述视为已通过集成验收。

第二轮按 `docs/coordination/ADR-002-OFFICIAL-CODER.md` 和 `docs/coordination/workers/ROUND2.md` 修订 v1.1：取消 Coder 源码 hook，分离公共/内部权限，统一全 UUID Namespace，补真实 Home 任务、Runtime 只读准入和实际资源对账。

W2 先提交可信链路与 v1.1 候选，W1/W3 消费同一 schema 与样例进行用户态集成验证；统筹冻结后给 W4 明确的 API 版本与 Git ref。旧接口与代码不得直接上线。
