# R20D：原 W3 收口设备绑定和真实备份校验，原 W5 随后复验

输入：中央 `docs/reports/W5-R20C.md`；你当前 `d2a04ea`（产品 `2e56192`）；包 `/home/jay1an/coder/target/ssd-maintenance-r20c/bundle-r20c-20261123T141738Z`。该包尚未放行。保留已通过的默认无动作、诊断、生成器、e2fsck 停止等流程，只做以下定点修订。

1. **唯一设备绑定。** 所有阶段统一使用核验后的 `identity.source/uuid`；`--device` 若保留，必须在任何写操作前与实际 source 核对，不符拒绝。不能验证 `/dev/sdb1` 后拿另一参数执行 fsck/tune2fs。helper `state` 同样传这个**块设备**，不能传 `/data`：现有 C helper 直接把参数交给 quotactl 的 special（须块设备），见原 W1 `scripts/storage/quota-helper.c` 和系统 `quotactl(2)`。同步 README/计划。
2. **备份绑定及持久副本前置。** marker/manifest 必须校验本节点、实际源 UUID、本次归档/摘要/时间，不接受另一节点或另一份源的记录。区分“tmpfs 本地归档”与“control 独立文件系统已收到并验证的备份”；**没有 control 实际副本验证，offline 不得放行**。给小型实际校验/导入入口，把传输结果绑定到本次归档；不能仅靠手填 verified=true/存在本地 marker。无新认证服务，复用现有记录即可。
3. **文件读取和真实 fstab。** 缺失/不可读/损坏的 fstab 或备份记录都结构化失败，无 traceback。R19 真实两节点 fstab 写的是 `/dev/disk/by-uuid/<已登记UUID> /data ext4 defaults 0 1`，你当前只接受 `UUID=...`，会拒绝现场正确配置；用已给的真实行做 fixture，接受指向同一已登记设备的合法形式，保留原 source 写法，仅改该行 options，其他行保持不变。
4. **实际核对源与备份。** 生产入口须核对源的条目/文件内容与字节/数字属主/模式/链接/ACL/xattr 和归档，不仅 `tar -t` 成功加摘要自洽。control 收到的副本也须实际验证后产生记录；校验未完成、源已变化、内容或元数据不符均不得卸载。tmpfs 中转须核实实际为独立 tmpfs 且有真实容量上限；README 的归档 0600 为 root 所有，远端普通 jay1an 的 scp 无法读取，需给合法、限定权限的转出步骤，不能改成全局可读或放宽 sudoers。

计划 `run_from` 与命令同步：选择明确包根运行，或给绝对入口；不要把相对 `bin/...` 命令标成任意 cwd 可直接照抄。

W3 用最终包入口做定点测试（保留已有 selftest）：

- source=/dev/sdb1、参数=/dev/sdc1 或系统盘 → 在任何卸载/写配置/fsck/tune 前拒绝；helper argv 取核验设备。
- node02 marker/UUID 用于 node01（即使归档字节相同）→拒绝；同节点旧/错归档、control 副本缺失或不匹配→拒绝。
- fstab 缺失/不可读/损坏及实际 `/dev/disk/by-uuid/` 正例；默认无 execute 仍零外部调用、零写入。
- 临时目录真实归档与源比较正例，以及内容/模式/链接/xattr 被改的负例；ACL/root 异属主实际能力未测就明确待现场，不把模拟当实测。错误备份不能因重算自身 hash 就变成正确源备份。
- 非 tmpfs/归档超限、验证失败均无后续危险动作。命令替身只模拟主机/挂载/传输边界，不替代真正比较代码。

新包不得覆盖旧包。交 `docs/reports/W3-R20D.md`、源码提交/包路径/简短复现命令；自测失败必须非零，先自测通过再交 W5。**W3 现在做 → 完成后用户再转同一提示词给原 W5**，W5 写独立 `docs/reports/W5-R20D.md`，只增量复验这些目标和默认无动作；不重跑旧业务/整树 SHA。

W1/W2/W4 暂停，不新 worker。只自有临时文件/命令替身；无 sudo/SSH/kubectl、真实盘/用户数据/服务/备份写入、下载安装或部署。R19 是既有观测，不要求用户再采整套；实际执行前仍做即时检查。包通过后再由统筹确认具体现场变更。
