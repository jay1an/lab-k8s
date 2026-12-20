# R50 第十二轮验收

2026-12-20。中央 0974e426，W4 6c29c133 至 70cbe80f，代码 9da79407。未合流、未改线上配置、未绑定正式账号。

在 W4 工作树 deploy/coder-candidate/r50/cloud 运行 bash test-local.sh，退出 0。50 项 Python 测试通过（165.876 秒），包括隔离 Nextcloud 全局本地访问关闭时的定向读写、对照用户和撤销。中央补测用 64 字符合成 UID 与临时渲染状态，所有挂载操作均为模拟。

在中央运行：

```bash
python3 -IB scripts/review/r50/single12.py /home/jay1an/coder/worktrees/w4-round6-joint
```

- test_lifecycle、test_journal_different_id 通过。单账号 active/revoked 校验成功，撤权编排器拒绝同名新 ID。
- test_replaced_mount 失败。single-account.json 提供直接 remove 指令，nextcloud_external.remove_mount 按名称与用户选择第一项。在旧计划已撤销、同用户同名普通 DAV 指向其他主机和根目录时，仍发出 files_external:delete 982 与 lab_exchange_dav:revoke。存在误卸载风险，不涉及删除卷文件。
- test_journal_backend_drift 失败。保持 ID、用户、名称、host 和 root 一致，只把定向存储改为普通 DAV，exchange_revoke._mount_state 以字符串包含 DAV 判断，仍视为 present。此项验证了决策函数，未实际执行删除。

正式环境两个工作区各 1/1，Cloud 4/4，重启均为 0。未见 lab-exchange-longhorn，lab-runtime-workspace 暂未覆盖 PVC/PV。后续仍需正式准入、身份与停机接线及实际停写卷日备恢复。见 [W4 修正任务](../coordination/workers/r50-exchange-13/W4.md)。
