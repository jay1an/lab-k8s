# 原 W3：接入已到位的 W1 包

沿用原分支，只收口R17平台包，不重做功能或全量测试。

W1已完成，ref `f6f9e90`，包 `/home/jay1an/coder/target/ssd-pilot-r17/host-r17-20261123`，真实入口 `bin/ssd-host`，交接 `handoff/handoff.json`。

你的平台包 `/home/jay1an/coder/development/target/ssd-pilot-r17/platform-4d173524` 仍写 `w1_r17_entry=pending`。消费上述实际入口/handoff，生成新的平台包目录，更新来源、配置映射、运行/预检命令和阶段计划；不只是删pending文字。仅验证这条包间接线与缺输入拒绝，不重复SHA/旧业务矩阵。

交 `docs/reports/W3-R17F.md`，给新包绝对路径和验证结果。W1的真实节点能力/额度/token/挂载等required仍保持阻断，不伪造Ready。

不root/SSH/kubectl/真实库/Secret/实际data/部署/下载，不新worker或工作树。新包交付后由原W5验组合包。
