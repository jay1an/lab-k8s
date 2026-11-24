# R20E：原 W3 收口阶段和控制端交接，原 W5 后验

输入：中央 `docs/reports/W5-R20D.md`；你当前 `ff41c19`（产品 `f018b1e`）；包 `/home/jay1an/coder/target/ssd-maintenance-r20d/bundle-r20d-20261124T062500Z`。上轮设备/marker/fstab/源档比较四项已过，保留，只修本轮三个交接目标。

1. **明确分主机、分阶段，不做跨主机 full 自动执行。** 最小方案：`full` 仅输出完整计划，`--phase full --execute` 在任何调用/写入前结构化拒绝，提示分别运行本地阶段和 control import；默认 full 零动作保持。文档/生成 plans/入口一致，顺序为准备条件→compute precheck/backup→control import→记录回传→compute fstab/offline/verify。prepare 是工具/条件盘点而非自动安装，不混在 verify 之后；不得把 control import 混入 compute 阶段循环。W5 按这一明确支持范围验收，不要求跨主机全自动。
2. **control 导入要验证实际最终文件。** 核对当前实际 control hostname 和目标独立 `/data` UUID `885c6f80-ad07-4926-a066-46a997e380d8`，不允许 compute 冒充 control。传输文件/manifest 的本次归档名、node/source UUID、size/hash/成员/ACL 一致。复制到最终目录后，再读最终 dest 的 size/hash/权限确认；通过后才写 control record（含实际 control host/fs UUID/绝对非空路径、最终 size/hash、node/source/本次归档和验证时间），复制/复核失败绝不能留成功记录。复核记录引用的实际文件，不仅源传输文件；不要覆盖不属于本次操作的备份。

   compute offline 只验证导入的 **control 侧证明**，不能拿远端路径在 compute 上做 `is_file()` 然后不存在就跳过。必需字段/绑定/新鲜度缺失即拒绝，保留 marker/源变化拦截。明确证明是 control 实际验证时的观测，操作员在 offline 前从 control 完成复核并回传本次记录；不宣称 compute 已实时看到远端文件。给可实际执行的 control 复核方式，损坏/删除最终 dest 时不能继续产生有效记录。
3. **权限和交互命令补齐。** 将 control 收件区与 root 验证区分开，给一次经批准的 `sudo install -d` 创建及准确属主/模式、`sudo ... --phase import` 和记录转出命令；支持普通账号 jay1an 通过 SSH/scp 输入密码。可用 control `/data/lab-storage-maintenance/incoming` 为 jay1an:0700，最终 verified 为 root:0700，父目录有必要的受限穿越权限；不要只写普通用户无权执行的 install。compute root 读取 0600 归档执行 scp，control root 校验/复制，记录以限定权限导出供传回；不要放宽 sudoers/全局可读。使用本次入口返回的完整文件名，避免通配符选到旧归档。control 旧 Home/NFS/数据库保持。

同步 README 标题和两节点 plans，并将主机/执行身份/路径/阶段一一写清。准备条件中已知缺包照旧记录，本轮不安装或下载。

W3 打包前用最终入口定点测试：

- full 默认零动作；full+execute 结构化拒绝且零动作；按文档分阶段的完整正例可得到 control 记录并进入 compute offline，不在 import 前离线。
- control 正例最终 dest 读回成功才有记录；copy 失败、copy 后损坏/截断、dest 删除、错 host/目标 UUID、错归档名均失败且无成功记录。
- offline 的 control 路径/host/fs/size 等字段缺失或不符、过期记录均在卸载前停；不能用 compute 上路径不存在当成跳过验证的理由。
- 用非 root 身份+临时目录/命令替身验证收件/记录转出路径的命令和权限逻辑；root ACL/异属主真实行为留现场，不能假称已测。保留已有默认无动作/错盘/跨节点记录/e2fsck 等回归，不重跑旧业务矩阵/整包 SHA。

交新独立包与 `docs/reports/W3-R20E.md`，包含简短可复现命令。**先原 W3 完成并自测→用户再转本提示词给原 W5**，W5 仅增量复验本三项，写独立 `docs/reports/W5-R20E.md`。W1/W2/W4 暂停，无新 worker。

仅自有临时文件和命令替身，不 sudo/SSH/kubectl、不实际数据/服务/备份写入、安装下载或部署。R19 现场事实保留，不让用户重采整套；真实操作仍需统筹审阅具体变更后与用户确认，当前 R20D 包尚未放行。
