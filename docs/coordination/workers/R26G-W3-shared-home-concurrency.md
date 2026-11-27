# 原 W3 R26G：只修共享目录例程的两类错误

沿用原树/分支和6dd82f7，目录启动调用点、单进程边界、网络3项及W1镜像接线已接收，
不用重做网络/镜像/模板框架，不重新下载或跑旧矩阵。

中央本轮已执行：你的ensure_dev_test.py、check_workspace_startup.py和HomeInit Go目标通过；
但两个新的普通用户文件系统用例失败：

```bash
python3 /home/jay1an/coder/development/scripts/review/r26-regressions/parallel_dev.py \
  --source /home/jay1an/coder/worktrees/w3-round6-joint
python3 /home/jay1an/coder/development/scripts/review/r26-regressions/unreadable_dev.py \
  --source /home/jay1an/coder/worktrees/w3-round6-joint
```

1. `probe="$dev/.lab-home-init-$$"`：不同Pod可以有相同PID，同Home同时启动就会撞名。
   第一例仅把实际脚本的$$替换成相同42来模拟这一环境，真实并行跑两个非root进程和文件
   系统操作，确定性复现一个exit1/File exists；不是启动真实PID namespace或真实Pod。
   用唯一探针目录，不按PID唯一性假设。同样为遗留目录修复临界区做互斥或等价安全处理，
   避免两个进程都检查旧root目录后，后一个却搬走前一个刚创建的可写dev/文件。
   保持有界等待、进程中断/重复启动可恢复；只锁本人卷，不改别的用户。
2. `[ -z "$(find ... )" ]`未检查find失败。第二例使用真实非root不可读且非空目录、模拟
   stat root属主（与你现有测试同方法），find报Permission denied但脚本exit0并把原目录
   搬到backup、新建空dev。不能把“无法确认是否为空”当作空：明确检查枚举状态，失败时
   保留原路径/数据并报告；保持symlink/非root自设只读/非空拒绝。

修订同步到普通workspace启动与HomeInit的实际脚本，补两路径一致性和并发/不可读回归。
不递归chown、不chmod777、不root/改sysctl/重置Home Initialized，不靠删数据让测试过。
保持Agent init能在成功后继续执行，失败明确阻断；不让辅助脚本意外污染后续启动逻辑。

镜像9dac…引用已由统筹在**私有非root containerd**导入/解析成功，Buildah缓存摘要不同
不是本轮发布阻塞；W5两UID真正只读根/drop ALL/loopback ping已过，不再等W1/W5重做。
真实节点导入/模板激活/网络/路由仍交统筹联合，不启停现有工作区。

交小提交与 `docs/reports/W3-R26G.md`，只跑新2入口+原目录目标测试；不重拍图/重编镜像/
重跑NAS或全平台矩阵。W1/W2/W4/W5暂无新任务，不新worker/自动消息，不访问真实账号/
Secret/集群/用户目录，不部署，保你原未提交文件。
