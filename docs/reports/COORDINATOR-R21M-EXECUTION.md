# R21M：基础阶段已授权，等待主机终端步骤

2026-11-24，新加坡时间。用户明确答复“执行”，覆盖OPERATOR列明的两compute依赖/模块/镜像/专用目录、control独立备份导出及Longhorn/CSI/SC安装。授权持续有效，不因下一次对话重复确认。

统筹执行只读预检：三节点Ready，longhorn-system尚不存在；control /data UUID/NFS检查通过。控制节点sudo -n仍要求密码，两个compute BatchMode SSH均拒绝无密码登录，因此必须由用户终端完成已准备命令。没有借助特权Pod绕过主机密码。

已将任务私有APT明确设为DIRECT，避免继承系统APT代理；USTC来源、签名校验、限速和串行不变，不改全局配置。10项护栏回归通过，包内脚本同步。

实际尚未执行sudo主机操作、镜像导入、目录/导出变更、节点资格或Helm安装。用户完成两台node_prepared=true/images_verified=14及control nas_export_prepared=true后，统筹核对并继续本次已授权部署；当前不先安装不满足前置的CSI。
