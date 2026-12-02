# 原 W1 R33J：只收尾构建与实际启动入口

沿用原会话/分支，接17785d0。读中央 `docs/reports/COORDINATOR-R34-REVIEW.md`。统筹已实际确认r33h两个UID默认Python均可导入Torch/Jupyter，OCI也已完整导出，config908020与镜像一致；这两项关闭，勿再重下或重组Python树。

原R33H尚欠的部分请一次做完，不改W3或等W3补：

1. 修现有build.sh：同目录monitor/status不存在，明确从已接受canonical路径准备上下文；缺输入在创建容器前拒绝。固定实际overlay store，全部from禁pull，失败/信号只清本次容器/临时文件。当前脚本的PATH/LD配置与实际r33h不符，gpu-smoke无复制步骤；使重建入口与交付镜像一致。旧Dockerfile同步或明确废弃，README改为当前入口。
2. 交可执行的本机smoke，实际加载模板的passwd/group/LD_PRELOAD/NSS→ensure-dev与短用户名Home，而不只是文件存在；UID31011/31012、非root、只读根、明确可写tmp/home。启动Jupyter/code-server检查真实HTTP，完成后回收/wait。可以复用模板脚本作输入，不必把ensure-dev永久烘焙进镜像。
3. gpu-smoke要有明确镜像内绝对路径/命令，或明确随操作包提供并实际以该镜像运行。无卡exit2/unavailable；实卡计算留联合现场，不伪造成功。不因无卡停止完成可在本机做的入口检查。

不接受再次交“完成”但把1/2留待他人。保留已可用r33h/OCI；确需修层才另名导出，不为报告变化重复导10GB大包。最终交完整OCI manifest引用、环境ID、包路径和可重复命令，更新 `docs/reports/W1-R33J.md`，本地提交不push。

不新增功能/版本升级/下载/全SHA/旧矩阵，无root/节点导入/集群/账号/真实文件/NAS/Tailscale动作，不新worker或自动联系其它会话。
