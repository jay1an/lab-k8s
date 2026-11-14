# W4：保留第一版界面，修正表达并接真实公开 API

你的独立 Portal R3 已导入统筹评审分支，类型、20 项测试与构建复验通过。布局可供用户预览，当前成功交互仍是 fixture。不要重做框架或改样式方向，不拆代理。

从 `/home/jay1an/coder/development` 的 `coordination-round4-v1` 建独立 `worker/w4-round4`。先读 `AGENTS.md`、`docs/reports/COORDINATOR-R3.md`、公开冻结 OpenAPI、原 R3 任务和 root 约定。范围仍仅 `web/lab-portal/` 与 `docs/reports/W4-R4.md`。

## 修订重点

1. 减少普通用户界面中的实现说明：去掉“后端而非网页执行权限”“数据库事务”“按钮隐藏不算权限”等工程解释；账户 UUID 放可展开详情或复制入口，不占首页主信息。保留对用户有用的额度、申请、存储保留与错误说明。全部产品文案仍英文。
2. Home Ready 仅表示存储条件满足，不能直接写“Workspace launches are allowed”，还可能受账号/额度/授权限制。改为存储已就绪及准确下一步；容量、未配置、未知用量仍区分。
3. 首期没有真实强停流程，隐藏/禁用 stop_running 选项并明确撤销影响后续启动；不能弹出“已停止运行中工作区”的成功反馈。若后端拒绝不支持请求，显示其真实错误。
4. Scratch 未启用时首页卡片也明确未启用，避免单独“0 B left”暗示已交付的正常容量。Premium 未开放始终显示关闭原因，不能承诺可创建。
5. 保留 fixture/live 严格区分、Preview 横幅与不回退。统筹实测公开 GET/申请/批准共 18 个 HTTP 返回通过完整 JSON Schema；不是 W2 从未实现。对接前先核对本标签真实 producer，不再仅依据旧报告判断。
6. 补实际公开接口往返：用真实 Lab API 与隔离数据库（Coder 可明确 fake）验证 Cookie→/me CSRF→提交→管理员审批→成员看到 Grant/决定→撤回/错误。至少真实使用你的 LiveApi adapter，不能只 fetch mock 就说联调完成。接线环境由统筹合成 W1/W2 修订后提供；可以先交文案/交互修订，再补实际 ref 的联调。

重点测试：advanced 无管理入口、独立管理员、自审批拒绝、Home 未 Ready、API 故障无假成功、重复提交、撤销不谎报强停，以及 390px 手机宽度的布局/焦点/弹窗。修 fixture 导航后刷新丢失 mode/persona 的问题，显式演示模式在导航/刷新中保持；不能用 live 失败回退解决。继续普通用户工具与回环预览，不自行改网关、证书、集群或公网入口。

交 commit、`W4-R4.md`、截图与预览位置、真实接口测试所用精确 ref 和未执行项。用户对第一版页面的反馈由统筹后续补充；本轮先处理以上明确问题，不因等待反馈停工。
