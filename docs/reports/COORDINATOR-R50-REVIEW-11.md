# R50 第十一轮合流与单账号预检

2026-12-20 新加坡时间。中央 ffa09d9f 至 aeb43561，按顺序合入 W1 682a62d3、W2 f7ea5c99、W3 7e66f666、W4 6c29c133 对应的第九至十一轮共 18 个提交。保留原工作树和无关改动。

## 验收

- W3 ca5f40c4 将创建代次与撤权代次分开验证。先在临时组合目录，后在中央用 scripts/review/r50/joined09.py 重放。真实隔离 Keycloak 与 PostgreSQL 同步，模拟卷绑定和 Coder。PVC 创建代次 1，撤权代次 2，执行一次停机与一次暂停。替换 UID 拒绝操作。三个用例均通过。edges09.py 三项通过，覆盖独立锚点、未知证据和清理后重放。
- W1 八项、Policy 临时库十四项无跳过、Runtime 全包、combine.sh 七项、pilot.sh 生命周期和服务端 dry-run 通过。
- W4 test-local.sh 通过 Go 和 40 项 Python 测试，包括隔离 Nextcloud 挂载回退、双账号隔离及上传途中撤权。
- 从中央重编 Runtime 与 DAV。候选 webhook 仅匹配独立试验命名空间，PVC、Deployment 和 Pod 共六项服务端准入检查通过，试验资源已释放。未修改现网 webhook。
- 四个 Home 均有 30 小时内备份。正式交换卷为零，缺 lab-exchange-longhorn 和 PVC/PV 准入。未变更任何学生工作区、个人文件或账号。

## 单账号试点

两个计算节点缓存仍为 041b5ec5。新镜像包含 /readyz、/livez，已检查 OCI 内容和内置二进制一致。固定摘要 sha256:5224fcd3e2c496df7c6b013942bef7f88811903644d3baac0649e53380685bed。只分发 DAV 的模拟 SSH 测试确认每个归档只有一个镜像。两节点非交互 SSH 均拒绝，需在 01 交互执行。

```bash
cd /home/jay1an/coder/development
bash scripts/operations/exchange_stage.sh --stage-dav &&
python3 -IBu scripts/operations/exchange_cache.py
```

缓存通过后用独立测试账号和新卷验证跨节点、撤权重试和停写，核对新锚点后验证加密备份与隔离恢复。旧 exchange_trial_restore.py 和 exchange_lifecycle.py 的历史备份调用缺独立卷锚点，不能直接用于本轮。上线前仍需接通正式准入、存储类、单账号身份同步、停机清退和交换卷日备。正式试点限专用验收账号，不用在读学生账号做禁用演练。

## 后续环境管理

先让学生在持久 Home 中自行管理项目依赖和 Python、Conda 环境。之后增加个人镜像库与门户选择器，支持从仓库导入或上传私有镜像，经兼容性验证后按摘要选择。公共基座经审核共享，Dockerfile 构建后置。暂不做实验结果管理。
