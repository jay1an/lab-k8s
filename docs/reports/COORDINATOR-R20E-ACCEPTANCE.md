# R20E：旧维护执行链路通过，随后按用户新路线暂停

已读取 W3 `ad64a2c`（产品 62487f3）与中央 W5-R20E：执行链路合成验收通过。复核实际计划已含 `host: control` 的 import 标注，W5 的主机标注建议不再作为代码阻断项，不重派旧修复。

仅做只读准备检查：三节点均 Ubuntu 24.04.5 amd64；control APT 已用 USTC 镜像；control 模拟安装 acl 为新增1包、无升级/移除；缓存 quota-helper 为静态 amd64 ELF。未执行安装、下载或写入备份目录，也未生成/运行新的 root 准备程序。

用户随后提出 Longhorn SSD Home 合一，并明确选择每用户 RWX 以保留跨节点多工作区共享。新评估见 `docs/coordination/LONGHORN-HOME-DESIGN.md`；旧 R20E 包归档，暂停目录 NFS/project quota 的现场步骤。现有 NAS Home/账号/平台/数据保持，未实际切换存储后端。
