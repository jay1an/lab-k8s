# W4：按用户反馈修中文资源页与退出

你是原 W4，沿用 `/home/jay1an/coder/worktrees/w4-round6-joint` 和原分支。先保留自己的改动，安全合入中央 `coordination-round12-start`；不新开 worker/分支。统筹负责合流、部署、真实浏览器验收，你实现界面。

## 背景与约束

官方 Coder 2.38.7、Policy、Resources、Portal 已在候选运行。入口 `https://coder-candidate.lab.internal/lab/`，issuer `https://idp-candidate.lab.internal/realms/lab-candidate`，仅OIDC，IdP五位密码；新 r8-member 与 r8-admin，权限来自真实 Coder UUID/Policy。当前全零额度、Home未配置，没有模板/工作区。三节点中控制节点无GPU，两计算节点各登记2张T4。NAS是集群外部存储，不加入Kubernetes。

用户要求快速开发、认真测功能；不做每轮整包 SHA/重复发布封装，不重跑旧全部矩阵，不造演示数据。只改 `web/lab-portal/`、必要的 `deploy/lab-portal-candidate/` 前端配置和 `docs/reports/W4-R12.md`。不改上游 Go/React、W1/W2 文件，不 sudo/集群写/读live私有账号；统筹处理现场。

## 第一优先：能正常退出、换账号

- 正式 JSON 缺 schema_version；W2 会修 producer 为 `lab.identity-runtime.v1` 五字段。正式 JS 还把 trustedIssuer 编成 void 0，必须修生产构建输入/说明，明确提供 `VITE_IDP_TRUSTED_ISSUER=https://idp-candidate.lab.internal/realms/lab-candidate`，不能从未经验证的 JSON 自我信任或删除校验。
- 用正式构建的实际页面与配置组合验证，不只单测手造对象。依次证明 Coder撤会话→IdP确认退出→回门户→再次登录可输入另一账号。失败仍如实显示“退出未完成”，不假绿。
- 新鲜单流程登录正常，旧callback错误能从门户重试，不重放code/state、不绕过校验。不在日志/截图暴露凭据或一次性回调参数。

## 第二优先：资源页按这个方案落地

1. 去掉顶部计算节点 CPU/RAM 容量总和卡片。顶部保留计算节点数量和 GPU 按真实型号分组的数量，例如采集已确认后显示 `Tesla T4 × 4`，同时给出已分配/剩余卡数。硬件未核验时标“集群已登记，硬件信息待采集”，不伪造物理值。W1正在补真实GPU清单。
2. 每个节点保留自己的 CPU、内存容量、可分配、已分配和实测用量；使用清晰的进度条。**调度分配 requests 与实测 usage 分两条表达**，不能把低利用率当作可再分配。
3. 每张GPU展示型号/显存容量及用量条；有实际采集才画实际使用比例。未知值显示待采集，0就是0；不硬编码T4显存、不将未知画成0%。
4. 已确认没有GPU的节点不渲染整块GPU区。GPU数据缺失/驱动异常的节点不能直接当成没有GPU，需保留明确提示。
5. 修掉误标：现在 NodeCard 只要 gpu_telemetry != fresh 就贴“数据过期”，连 unknown 和无GPU控制节点也受影响。unknown=尚未采集、stale=确实过期、unavailable=暂不可用，按数据来源分别显示；GPU缺失不让CPU/内存都变过期。保留真实过期/断网告警，不能把 fresh_until 检查删掉。
6. 角色过滤只展示真实存在的角色；去掉预设“存储节点”选项及NAS即K8s节点的暗示。NAS放外部存储说明，不加入节点统计。
7. 额度卡也使用用量条：已分配＋启动中预留＋剩余。预留说明是“启动中，已先计入额度，确认后转为已分配”，不是机器实测占用。上限0/未配置分别显示未开放/未配置，禁止0÷0或空值变0。
8. 临时盘改为“本地临时存储（Scratch）”，当前显示未开放。说明它用计算节点数据SSD、按工作区隔离并硬限额、Pod销毁可回收；不承诺重启/换节点保留，重要结果写Home/NAS；本轮不真正开启Scratch。

## Coder 导航：先给最小可行方案

用户明确指的是 **AI Agent/聊天页面**，不是工作区连接Agent。前者未配置，隐藏其入口；终端/Jupyter/VS Code所需工作区Agent保留。

同时补显眼的“返回实验室门户”入口。优先核实官方 v2.38.7 的 `CODER_SUPPORT_LINKS`、`location=navbar` 是否在当前版本/许可可用；它在最新文档出现，但不能据此假定开源版一定有效。给出可直接部署并实际看到的方案；若没有官方隐藏AI页面的选项，说明最小UI改动/影响，由统筹选择，**不要为两个导航改动重建整个上游或绕过许可检查**。不做仅凭DOM字符串替换就宣称成功的实现。

## 交付和测试

先提交退出修复，再提交资源页，方便快速验证。类型检查和涉及的组件测试即可，重点覆盖：正确生产退出配置、fresh CPU+unknown GPU不误报、无GPU区隐藏、异构GPU型号汇总、用量条含0/空值/超限。提供生产构建命令和截图/浏览器实测结果；没有跑真实浏览器就明确写未执行。统筹最后用真实页面验收，不等一整套发布包。
