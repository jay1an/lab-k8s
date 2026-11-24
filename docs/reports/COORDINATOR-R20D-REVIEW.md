# R20D：原阻断关闭，控制端交接仍需收口

已读 W3 `ff41c19`（产品 f018b1e）与 W5-R20D。接受本轮设备/marker/fstab/真实源档比较修复，不重开。现场仍未执行。

核对实际入口确认 full 的 STAGES 仍在 offline 之后才 import，且混合两台主机角色；control import 先验证 incoming 再复制，未对最终 dest 读回；control 收件目录的权限命令不完整。交原 W3 按 R20E 只修三组交接，再原 W5 增量复验。

最小范围将 full 明确为只读计划，执行分阶段，避免制造跨主机自动编排；control 侧最终副本证据须绑定实际主机/文件系统/路径/归档，compute 不以本地不存在远端路径为由跳过验证。工具安装和现场维护仍待具体批准，无新 root/SSH/数据操作。
