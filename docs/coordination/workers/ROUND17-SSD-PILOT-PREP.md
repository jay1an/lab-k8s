# R17 准备 SSD 实盘试点交付包

**现在只发原W1、原W3，两份同时开始。W5先不启动，等两包交付后再发。** 不需要新worker。W2/W4暂停。

| 原worker | 现在产物 | 依赖 |
| --- | --- | --- |
| [W1](R17-W1-host-package.md) | 计算SSD主机只读预检、真实执行器/安装包、限额和备份保护、保数据回退 | 立即开始，先交运行入口/配置小提交和脱敏handoff给W3 |
| [W3](R17-W3-platform-package.md) | 固定来源的平台组合产物、class/CSI/网络/模板/注册与阶段执行计划 | 现在渲染/组合，最后消费W1明确入口；不等其全包才开始 |
| [W5，稍后发](R17-W5-package-acceptance.md) | 最终组合包、失败阻断、保数据回退和联合验收命令 | 等W1/W3包齐且明确对应ref/路径，不用旧占位安装器验收 |

[本轮功能收口记录](../../reports/COORDINATOR-R16P-REVIEW.md)。冻结输入：W1 `2817c38`，Policy `e9262a6`，Runtime/CPU模板 `fb458dd`，Portal `0b3cde2`。只有必要的交付入口/部署配套可增量改；已过业务目标不返工，不重跑旧认证/Home/GPU/SHA矩阵。

包的公共约定：产物分别写中央忽略目录 `/home/jay1an/coder/development/target/ssd-pilot-r17/host-<id>` 和 `platform-<id>`，新目录不覆盖；每方只写自己的前缀。小handoff记录source refs、包路径、运行入口/配置schema、需要root的阶段、安装/验证/保数据回退和未解决输入，不放真实token/密码。

联合计划按“只读预检 → 补齐必要能力/输入 → 显式批准后主机安装 → 平台接线 → 小容量两用户/跨节点/越限/隔离/恢复 → 扩大额度”分阶段。32/48MiB可作小试点建议，**不是已批准实际额度或节点预算**；身份来自既有受保护登记，不凭文档猜UID/GID。

此轮只准备和本机模拟，不root/SSH/kubectl（含现场只读）、读取真实库/Secret、操作实际/data/系统盘/用户workspace或安装/导入/部署。缓存优先；必要新下载遵守大陆可信镜像优先、代理最后与总5MB/s/单下载者规则。包验收后再由统筹组织用户sudo窗口。
