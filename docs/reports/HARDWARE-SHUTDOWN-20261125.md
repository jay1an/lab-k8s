# 硬件升级停机交接

2026-11-25，新加坡时间。用户要求保存进度并关闭控制节点和所有计算节点。

## 已保存的工作

- 停机准备时源码 HEAD：b5d6834。R21U 后端已上线，两个连续真实观测周期通过，详见 COORDINATOR-R21U-LIVE.md。
- Longhorn 1.13 已部署在两个计算节点；只使用各自 /data/longhorn，控制节点 /data 为临时 NAS。RWX、容量限制、1→2Gi 扩容、NAS 备份和独立恢复已验证。
- 两份 Longhorn 测试卷目前均 detached。用户原 Home 尚未切换到 Longhorn，两用户现有 Home 各100GiB。
- 后续工作：真实用户 Longhorn Home 初始化、门户申请/审批/备份/跨用户权限，以及登录态历史工作区 API 验证。所有 worker 暂停。
- W5 未提交报告仍原样保存在 docs/reports/，未代提交；.kube 不读、不改、不暂存。
- 停机前节点、Pod、PVC、Longhorn 卷和 git 状态已保存至 target/hardware-shutdown-20261125/，不包含 Secret 导出。

## 停机准备时的运行情况

- 三节点 Ready：control 10.0.0.179、t4-01 10.0.0.213、t4-02 10.0.0.110。
- 一个旧 CPU 工作区仍在运行：workspace 3aaf7f16-e95f-4e45-a454-40a120aa249f，namespace coder-u-ef9e04e7-5ecd-4248-8d0f-00eaf4a11286，在 t4-01。必须先通过 Coder 正常停止；停止不删除 Home。
- 停机入口：scripts/operations/hardware-shutdown-20261125.sh。默认只检查；--execute 才执行。运行前要求没有活动工作区、没有附着的 Longhorn 卷、没有运行中的 Longhorn 备份/恢复。检查失败中止，不自动删除或强拆卷。
- 计算节点 SSH 密码及三节点 sudo 密码需用户在终端输入。统筹无法无交互提权，不能据此声称三台已关机。

## 开机后

1. 先开控制节点，等待 Kubernetes、PostgreSQL、临时 NAS 恢复，再开两个计算节点。
2. 检查 /data 挂载和 UUID 正确，尤其不能让 Longhorn 数据路径退回系统盘。
3. 三节点 Ready 后，在控制节点恢复调度：kubectl uncordon lab-t4-01 lab-t4-02。
4. 检查 Longhorn、临时 NAS、门户及 Policy/Runtime 健康，再通过 Coder 启动工作区。
5. 新网卡 mlx5_core 驱动已加载；t4-01 新接口 ens11np0，之前仍由 eno1/10.0.0.213 联网。硬件升级后先核实接口名称、IP 和实际链路，避免直接重写网络配置。

本记录保存准备状态；实际停机执行结果另见 target/hardware-shutdown-20261125/execution.log。没有完成日志时，不视为已关机。

## 用户追加授权：强制停止工作区

2026-11-25T01:32:22.607482+00:00：用户明确要求强制停止唯一旧CPU工作区。scale子资源被既有准入拒绝，未修改准入。随后删除准确Deployment并前台级联回收Pod，Pod已消失，Home PVC仍Bound，未删除PVC、文件或账号。关机入口只读预检已通过，未执行root关机。Coder业务build状态未通过官方stop更新，开机后应先用Coder正常stop/start生成新build，不手工重建旧Deployment或强改账本。

停机预检入口增量修正：无活动Pod时，标记deletionTimestamp的控制器不误作仍需运行；恢复完成的Longhorn卷可能保留restoreInitiated=true，不把历史启动标志当恢复进行中。仍严格要求所有卷detached、restoreRequired=false、spec/current/pending node均空。修订后实际只读预检exit0；Home PVC Bound，关机仍待用户交互执行。
