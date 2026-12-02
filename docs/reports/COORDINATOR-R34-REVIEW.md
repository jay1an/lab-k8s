# R34 首轮复核：状态入口及操作包尚未闭环

2026-12-02，新加坡时间。读取 W1 17785d0、W2 fea4039/0aa2959、W3 dfb3306/5ae7ff7；本轮新产品均未合流或部署，无真实账号/盘/目录删除。

## W1 R33H：解释器修复通过，交付入口仍欠缺

中央在提交后的 `lab.local/gpu-dev:r33h` 中，以31011/31012两个UID实际执行默认python3：Torch2.7.1+cu128、JupyterLab4.6.6、curses均可导入，默认解释器为Jupyter venv，tini/NSS存在；CUDA不可用是控制节点无卡，未当GPU成功。自有容器已移除，镜像未改。

新OCI已完整导出，约10.79GB、22层，config与缓存镜像ID908020eee172…一致；OCI manifest为`sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed`。仅读取必要OCI元数据，不做全包SHA。证据`target/review-r33h-image/review.json`。W1报告“导出中”已滞后，不能继续按未导出来阻塞。

尚不能把现有build.sh当可重建交付：引用的同目录monitor/status依然不存在；未禁pull/固定store/统一清理本次容器；源码PATH仍py313优先且缺实际镜像的部分LD路径，新gpu-smoke没有复制步骤，旧Dockerfile也不等价。W1报告自己未验模板NSS→ensure-dev/只读根链；不能转嫁成W3必须新增一轮GPU实现。原W1只收尾已要求的入口/可执行smoke，保现有镜像缓存，不重下载或重新设计环境。

## W2 R34：原两项通过，实际后续链有阻断

新增 `scripts/review/r34-migration-review.py` + Go overlay，使用独立回环PG/随机库；没有读取真实库。原W2两目标通过，无skip。新增实际入口结果：

| 检查 | 结果 |
| --- | --- |
| COPYING调用真实Admit拒绝新启动 | 通过 |
| switch后真实ClaimStorageTaskKind(longhorn)可领取任务 | 失败：Home为PROVISIONING，但任务为nil |
| begin拒绝另一owner的canonical Home claim | 失败：错误owner claim被接受 |
| begin/switch写入审计 | 失败：audit_events计数1→1 |
| plan在未准备库中只读拒绝 | 失败：表数0→35（CLI调用Store.Open自动迁移） |

Runtime的`processHomeTask`只处理领取到的task；没有task就直接返回。因此不能仅将Home写成PROVISIONING后声称会自动READY。修正常任务及租约/初始化/上报接线，不能SQL直写READY。

运行中的Policy还没有新Admit迁移门控。**只运行新CLI不能保护迁移窗口**；需明确先部署含门控的Policy及schema27，然后才begin。现场更新由统筹准备，不由worker执行。

## W3 R34：计划部分接受，不是可执行迁移包

原test_plan及实际脱敏audit计划通过，7份旧试验白名单正确。现交付明确只有check toolkit/README与fixture复制；没有实际PVC交接/复制/退役入口。其W2 stub也未接真实接口。

中央编译实际W2 CLI，在合成库产生迁移checkpoint后调用`status`，交原W3 adapter：W2 exit0、adapter exit2，缺workspace_id/home_claim/writes_blocked/epoch。实际协议为COPYING/SWITCHED/CANCELLED及嵌套target，不是stub预设的READY/BLOCKED/MIGRATING/VERIFIED。已有W2提交可消费，原W3继续对接并交可续接的operator入口，不能以旧“等W2”为完成边界。

证据`target/review-r34-migration/{review.json,worker-original.log,coordinator-new-chain.log,w3-plan.json}`。三个汇总suite失败分别覆盖上述新链、adapter、只读CLI；不是旧测试全红。全部自有数据库已DROP，PG停止。

## 分工

原W1 R33J、原W2/W3 R34F三份可同时发。W3可先完成独立操作包/主机检查，最终接W2修订命令；GPU与迁移独立。W4无活，W5等待实际候选齐全再短验，不新worker，不重跑旧矩阵/SHA。现场兼容地址和现有文件全部保持；用户已授权保留管理员迁盘、删除旧成员/试验，无需重问同范围权限。
