# R50 第十四轮合流与 Runtime 发布预检

2026-12-20。中央 00c8d3a7 合入 W1 1b1d9a23、8e360c8e，W3 5456270a、4e63c098，W4 187ec895、35b78001，合流至 3c5e63e7。保留 W5 的工作区改动。

- W1 8 项、W3 Runtime 全包、W4 含隔离 Nextcloud 的 75 项和中央 single12.py 4 项通过。合流前后 minimum14.py 读取正式试点 LimitRange，两份清单的 requests 都是 100m、128Mi、64Mi，limits 仍是 250m、256Mi、128Mi。W3 的交换管理预算同步上调，仅计一个管理 Pod，初始化清理后才部署 DAV。
- 中央 Runtime 全包、combine.sh 7 项、pilot.sh 生命周期及 Kubernetes 服务端 dry-run、edges09.py 3 项和 joined09.py 3 项通过。首次 dry-run 因正式 Webhook 已存在报 AlreadyExists，改用独立名称验证候选，未覆盖正式资源。身份联调使用隔离 Keycloak 与 PG，停机和换卷部分为模拟。与生产镜像摘要一致的初始化模板和 W1 生成结果完全匹配。
- 现场验收账号普通成员身份、Cloud 登录、共享库、原工作区 stopped、唯一 pending 绑定和原 Retain 卷均已复核。PG、etcd 备份通过。两在用工作区和 Cloud 正常。
- 仅重建 Runtime，离线镜像位于 target/r50-control.dCE9y741，摘要 8b29c0248e3b460b1884ca30198f45b5e4c693d36fee49b9ee3e106c095ddb01。已验证入口、镜像层、二进制内容和 Deployment 服务端预检。导入流程仅模拟通过，01 需要交互 sudo。未更新 Policy、DAV 或 bootstrap 镜像。

在 01 以 jay1an 执行以下命令。脚本仅在导入本地缓存时需要 sudo，检查集群、账号、卷和备份后滚动更新 Runtime，等待节点缓存及服务就绪，执行真实命名空间准入预检、原卷初始化及双副本核验，清理临时发布授权。保留原卷和绑定，不在此步开放目录。

```bash
cd /home/jay1an/coder/development
bash scripts/operations/exchange_runtime14.sh --apply
```

若失败，核对部署镜像、原卷、临时 Pod 与 RoleBinding。不能重建卷或伪造 ready。成功后先检查 target/r50-acceptance/verified.json 和实际清理结果，再推进正式身份同步、停机撤权、Cloud、工作区模板和交换卷备份恢复。
