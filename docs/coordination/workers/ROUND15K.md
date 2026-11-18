# R15K：W2退账后端通过，原W3一次修三项，镜像小修与GPU契约并行

共用QA基线 `coordination-round15j-chain-review-v1`，原worktree/分支继续，不新增worker。先读 `docs/reports/COORDINATOR-R15K.md`，此标签有明确的中央失败回归，不是可部署通过标签。

**W1、W2、W3三份同步发送。**

| worker | 本轮入口 | 先后依赖 |
| --- | --- | --- |
| W1 | [构建入口与Codex状态隔离](R15K-W1-build-entry-and-state.md) | 立即；实际OCI/只读根/双UID已过，不重下大包；如需可信workspace ID，先交最小env给统筹/W3 |
| W2 | [仅继续GPU契约与后端](R15K-W2-gpu-only.md) | 立即，CPU退账后端关闭，不等W1/真实A100/新NAS |
| W3 | [控制器与原生Pod三项收口](R15K-W3-instance-and-producer.md) | 立即，关键路径；不等W1/W2后续功能，不再等待已交的CPU退账接口 |
| W4 | 不追加同样管理页面任务 | 现有管理页由统筹验收；GPU表单等W2可执行字段/样例后，与W3 GPU消费并行 |

W3三项是：真实模板Deployment标签/Pod模板标签识别；成功释放旧实例后新代次标记清理；允许明确命名且有界的两个Kubernetes默认NoExecute容忍项，保留所有通配/控制面拒绝。一次提交、一次统一构建控制服务，避免拆成多次sudo。

W1的后续新镜像与当前CPU试验独立；W1若需模板小env，只等待契约/样例，不等整个镜像完工。W2交GPU字段后即可让W3/W4并行，不用等其全部测试或W1镜像下载完成。

统筹下一步：验收W3三项→统一准备Policy/Runtime更新包→联合导入必要镜像→先回收现场两条无Pod预留→用已有活动模板继续Pod/NFS Home/停止释放/终端IDE实验。新工具镜像再单独纳入目录；首轮GPU硬件验证为T4。worker仍不root/集群/真实库/导入/网关写，不重做Home、身份、旧矩阵或整包SHA。
