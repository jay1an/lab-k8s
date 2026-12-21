# R50 第十八轮验收

2026-12-21。W3 16c9b77a、ea3bf658、a42c89b3、2829129f 合流到 94003a78。合流前后均通过 Runtime 全包 go test -count=1 ./...、中央 home-exchange17.sh 七项和 dav18_live.py。现场 lab-t4-01 的 DAV Deployment、ReplicaSet、已调度 Pod 原样回放 3/3。调度后 Pod 模拟回收一次，模板指定节点、额外 init 容器和孤儿对象均未触发错误释放。尚待现场构建验证。

只构建 Runtime，target/r50-control.WsGsk1IZ，摘要 22cf937fa53924a4c04ade9dde1b9b3782a13a26ea0f00755e56ce306b913a7b。exchange_runtime18.sh --check 已通过。现场旧版 8b29c024，候选变更仅做 Kubernetes 服务端 dry-run。试点原卷健康，DAV 207/401/401/404，账号已停止，公共 CPU 模板保持原版本。未更改学生授权。

在 01 用 jay1an 运行 bash scripts/operations/exchange_runtime18.sh --trial。仅导入 01 镜像需要本机 sudo。完成滚动更新后用试点账号测试 Cloud 与工作区双向读写、清退挂载、停止及容量释放。无需操作 02 或重新初始化卷。若发布失败先核对 Runtime rollout 及实际版本。若验收失败，保留绑定、卷与原工作区，查对应构建日志及额度记录。
