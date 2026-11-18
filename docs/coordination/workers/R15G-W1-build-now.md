# 原W1继续：下载和构建是当前任务，不必等新的联合批准

沿用原工作树/分支，先合中央新基线，读COORDINATOR-R15F和原R15F-W1。底座事实修正已收到，当前仍未构建，继续把cpu-dev完成。

用户已授权Mac10.0.0.180:7890代理和合计5MB/s，普通用户隔离构建也已授权。缺Node>=24.9/Agent完整离线闭包属于你需要完成的下载/配方工作，不是必须等待用户root的阻塞。保持唯一共享锁+串行受限下载；若代理真实不可达则给具体连接失败，不能仅以“缺包”停在下一步联合。

固定兼容Node版本并真正修改Dockerfile/build脚本（现在仍Node22.20），安装dsh，不删除工具或吞smoke错误。取回完整平台payload与依赖，离线禁网构建并以两UID、空Home、只读根运行三个Agent/IDE/Python检查；正确入口和版本目录一致。只读root和user-state策略要实际实现，Codex NFS/SQLite/daemon策略和未验证跨节点边界明确。底座/Jupyter OCI本地复用，不重下，Registry不阻塞cpu-dev。

交本地OCI和真实启动结果；若发现明确构建故障修好再交。不得导入节点/改NFS/集群/真实凭据。GPU系列继续分清待验证，不把cpu镜像等同GPU权限。报告W1-R15G，文件仍只在原workspace-images/image-registry范围。
