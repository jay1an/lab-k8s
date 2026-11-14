# R5 合成示例

这里的节点、CPU/内存、GPU 型号/显存/用量、账号、工作区和 URL **全部为合成示例，不是现场盘点或实时数据**。混合 T4/A100 用来验证页面不会只显示等级标签；不代表现有集群拥有 A100，未开放的 Premium 池仍保持关闭。

时钟固定为 `2026-11-14T00:00:00Z`，新鲜度到 `00:01:30Z`。自动测试使用可注入时钟；真实时间已超过有效期时，不得把示例放到 live 模式继续显示新鲜。

- `resources-mixed-synthetic.json` 对应 ResourceSnapshot，包含 0% 利用率但已分配的 GPU、混合单卡显存以及不计入计算汇总的控制节点。
- `workspaces-own-synthetic.json` 对应 WorkspaceList，仅本人工作区。
- `connections-synthetic.json` 对应 WorkspaceConnections，包含官方直达、未配置应用、桌面 VS Code/端口预览的安全交接和无凭据 SSH 命令。URL 使用 `.invalid`，不能作为真实连接验证证据。

字段以 `../../../portal-resources-access.v1.2.openapi.json` 与 `../../../R5-RESOURCES-ACCESS.md` 为准。W4 在自己目录中添加停止/故障/过期等必要 fixture，不修改共享冻结文件。
