# R17K 验包收口：下一步仅现场只读检查

已读W5-R17K：两owner真实Policy请求及unit非默认路径通过，剩余阻塞仅交接元数据。统筹已修正文档，无产品改动、不再派worker。

最终包：`/home/jay1an/coder/development/target/ssd-pilot-r17/platform-final-7c4e08cb`。
来源包 `platform-2effe40b` 保留未改。仅修正HANDOFF两份/PLAN/SOURCES的包路径、W1 ref `9f49969`、冻结目录、安装目的地、实际owners/space_ids输入说明及新包时间，二进制/镜像/执行器未变。

文档一致性检查通过；新包 `stage/preflight.py --w1-only` 结构检查通过，`deployment_ready=false`保持。实际挂载/quota/NFS/CSI和身份输入尚未满足，不安装、不导入或变更集群。

全体worker暂停。下一步由用户在两计算节点运行仓库 `scripts/review/ssd-host-readonly.py`，只查/data独立挂载/允许UUID、ext4特性、现有quota-helper state、NFS服务及工具存在性。该脚本无写入、启用或安装命令，不扫描个人目录，不改盘/服务/配额。root仅为读取设备特性；输出后再制定最小安装窗口，未知能力不伪造Ready。
