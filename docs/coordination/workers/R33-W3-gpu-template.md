# 原 W3 R33：独立 GPU 模板与单卡试点组合

沿用原 W3 会话/工作树/分支，不新 worker/代理或自动消息。先读中央 `/home/jay1an/coder/development/docs/coordination/R33-GPU-PILOT.md`、`docs/reports/COORDINATOR-R32H-LIVE.md`。中央基线 `4a337f6`，当前 CPU active 已是 9d821070；你 R32G 同步已验收，不再改监控或原 CPU 现场版本。

**三份提示词可同时发。** 你现在先做 GPU profile/准入消费者/试点计划；最终组合依赖 W2 实际可信输入/登记契约及 W1 实际镜像候选。等小接口和成品，不用从开始就等待全部 worker 结束。

## 范围

- 复用当前统一模板模块和已有 GPU 消费逻辑，交 GPU 专用 profile/环境与独立受控模板的登记/执行计划；当前 CPU 模板 68050cc3、image catalog、默认环境和运行用户实例保持。
- 初期仅整卡 Tesla T4、1 张、1vCPU/2GiB 的候选；硬件 selector/runtimeClass/资源数由 W2 服务端可信 GPU binding 贯通 helper → 最终 PodSpec → 完整准入 Handler 校验，不能只测内部静态函数。
- Home 继续现有 RWX `/home/<短用户名>`，保 `/models`、`/datasets` 只读、新监控和既有终端/VS Code/Jupyter 能力；不恢复 Scratch/旧 SSD 开通入口。
- 保非 root、只读根、drop ALL、不加 hostPath/hostPID/privileged，不直接设置全卡可见；设备插件分配才是 GPU 入口。
- 对照既有 Runtime quota 投影，给出试点 owner 的 GPU 预算/Grant 生效步骤与可信释放观察，不手工 patch Quota 绕控制器。原 CPU/RAM/Home/其它用户权限保持。
- 在 `deploy/coder-pilot/workspace/profiles/` 及本轮独立试点目录交最小输入、模板/参数/登记调用顺序和现场验收命令。实际 UUID/Secret/镜像引用在统筹注册时回填；候选未齐时明确未可上线，但源码/profile/参数映射和必要测试仍应交付，不把占位值当可部署。

## 定向验证与最终组合

先用显式合成 fixture 运行当前 Terraform/helper/完整准入消费者目标；W2 小提交后再换实际服务/helper 字段，不改判据。核对 T4/1卡 selector 和资源、错误 count/type/owner/Home 拒绝，CPU 分支保持。

W1 成品到位后检查镜像入口/工具能力/环境登记一致，再交只覆盖新增 GPU 试点的联合步骤：创建一份新临时 workspace、小 CUDA 计算、CLI/应用连接、卡身份/用量、停止/删除与资源释放。现有 r22b 不纳入清理对象，不运行会停旧 workspace 的历史试验脚本。

无 root、节点/集群/真实库/账号/Secret/NAS/现有用户 Pod 操作，不导入/apply/发布，不下载，不改 W1/W2/W4 产品，不做公网/Tailscale 改造，不重跑全矩阵/SHA。

报告 `docs/reports/W3-R33.md` 列消费的 W1/W2 refs、实际目标结果及待统筹回填/现场验证项；本地提交，不 push。之后统筹合流冻结，再原 W5 短验，无需新 worker。
