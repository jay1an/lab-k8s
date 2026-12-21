# R54 在线包源及重启验收

2026-12-21。已核对 Coder 的 lab-cpu-small 和 lab-gpu-t4 两个活动模板，源码分别为 e0d7428314 和 e9bc3dc165 前缀。r22a、r22b 和 R44 验收账号使用已登记的个人盘和网络规则。已有工作区需通过 Coder 更新至新版。未替学生更新或停止正在运行的工作区，现场原有学生 Pod 仍为 0 次重启。新增账号尚需登记。

## 学生使用

新模板启动后可直接运行 `pip install 包名`。在同一工作区和镜像下重启后继续使用。包源连接 PyPI，包文件按上游 SHA-256 校验。没有开放工作区直连公网，其他索引、Git URL、需要系统依赖的源码包不在本次验证范围内。

## 验证和边界

- R44 真实 Coder PTY 执行 pip install boltons==24.0.0 python-slugify==8.0.4，自动解析 text-unidecode。服务端记录三份包下载。CPU 默认镜像、单卡 T4 的终端和 python3 内核均通过，重建 Pod 后再次导入，T4 验证 CUDA 张量计算。VS Code 备用镜像仅验证 Python venv 和 pip。NumPy、Torch、scikit-learn 项目页返回 200，未批量下载大型训练依赖。
- 回收临时 GPU 工作区和授权，原额度和预留复核通过，4 张 T4 空闲。CPU 验收工作区停止。包源 20 个测试、唤醒逻辑 6 个测试通过。
- 首次试用的自签名叶证书已移除。实际镜像仅设置 PIP_CERT 不足，已同时设置 SSL_CERT_FILE，保留原信任链、添加限制 DNS 范围的内部 CA。签发私钥不挂载。服务证书到期 2027-12-21 12:35 UTC，暂未自动轮换，须在到期前用同一 CA 更新 lab-python-index-server 并滚动重启服务。

## 时延

从 Coder 创建构建到启动脚本计时结束，单位秒。包源上线测试 CPU 首次 49.17，普通重启 8.75，T4 首次 16.24，重启 28.73。慢次中 provisioner 占 48.11，事件为 Home 等待完全卸载后再挂载。唤醒服务原来只看 CSI 挂载请求事件，若当时共享服务仍在 stopping，状态变为 stopped 后可能没有新的请求事件。现每秒复查，最多 25 次。每次确认仍有 CSI 请求，写入前再查，仅对 stopped 的指定卷标注时间戳，未修改挂载票据、RBAC 或卷数据。

调整后 CPU 冷启动 19.76，紧接着重启 12.57。资源准备分别 18.04 和 11.90。记录到冷启动唤醒成功，未证明本次命中延迟复查分支。T4 数字来自调整前。存储退避仍可能超过 30 秒。

## 运维

- scripts/operations/r54/index.py --apply 使用两台计算节点已缓存的固定摘要 Python 运行环境，按摘要挂载只读不可变代码，使用独立 20 GiB PVC、16 GiB 缓存预算。服务只通过 ClusterIP 暴露。每个已登记账号的命名空间仅为具备工作区及所有者标签的受管 Pod 增加到包源 TCP 8443 的权限。
- online.py stage、activate、rollback 对应导入、切换和回退。切换核对版本及两份验收标记。回退只改变后续模板选择。待已使用新版的工作区均退出后，才可撤销 r54-managed-python-index 规则和服务。保留 target/r54 部署记录和 R50/R53 依赖，禁止提交私钥和验收状态。
- check.py 为专用账号一次性分阶段验收入口，重跑前先核对状态。日常 CPU 计时使用 scripts/operations/workspace_latency.py --measure 或 --rapid。唤醒逻辑可恢复至 bfa7dbff 的 wake.py 后按 R51 重新渲染部署。
