# A1 已授权执行记录

日期：2026-11-17（Asia/Singapore）。**用户已明确回复“执行候选应用与入口阶段”。** 具体范围按 [联合清单](../coordination/JOINT-A1.md)：四镜像、40 新对象、两个五位密码 OIDC 测试身份及私有维护 owner、精确只读 token、候选库正常迁移与零额度输入、追加候选 HTTPS 网关及服务器域名映射。无需重复确认这个范围。Home/NFS、Runtime/准入、CPU/GPU 工作区和旧账号迁移不在本阶段。

固定执行包 `/home/jay1an/coder/development/target/prepare-a1-68d115ec`。A0 资源、私有数据库角色与持久卷直接复用，不重放创建或初始化。四 worker 保持暂停。

## 已执行

- 用户批准原话、范围和时间保存到执行包 `evidence/A1-AUTHORIZATION.json`。
- 执行前只读预检重新通过 **9/9**；31 个固定包文件 SHA256 通过。
- `evidence/a1-execution-before-{pv,pvc,controllers,nodes}.json` 已保存为 0600：12 PV、12 PVC、25 个全群控制器、3 节点。9 项预检确认旧平台 11 控制器仍停、A0 PG Ready/零重启和运行包 Bound。
- `sudo -n true` 返回需要终端密码。没有尝试收集密码、修改 sudoers 或通过其它接口绕过。

## 当前技术前提

已请用户在 `lab-control-01` 终端执行：

```sh
sudo python3 /home/jay1an/coder/development/target/prepare-a1-68d115ec/tools/host_step.py --bundle /home/jay1an/coder/development/target/prepare-a1-68d115ec --execute
```

它执行已获准的镜像导入/两候选域名映射/网关追加切换，成功后写 `evidence/host-executed.json`；密码只在终端输入。此处等待的是服务器身份验证，不是重新索要部署权限。当前尚未收到成功记录，未创建 A1 集群对象或账号，未启动新应用。

收到完成后核验记录、真实 manifest 别名与新 CA TLS，再按联合清单第 3 步继续 IdP → realm → Coder 私有 bootstrap → 两 OIDC 用户/RO token → OIDC-only → Policy/Resources/Portal → 零额度/真实浏览器/退出/持久备份。半途中断依据本次 checkpoint 核查，不盲目重跑建号或删除库。
