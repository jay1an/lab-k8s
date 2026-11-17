# A1 已授权执行记录

日期：2026-11-17（Asia/Singapore）。**用户已明确回复“执行候选应用与入口阶段”。** 具体范围按 [联合清单](../coordination/JOINT-A1.md)：四镜像、40 新对象、两个五位密码 OIDC 测试身份及私有维护 owner、精确只读 token、候选库正常迁移与零额度输入、追加候选 HTTPS 网关及服务器域名映射。无需重复确认这个范围。Home/NFS、Runtime/准入、CPU/GPU 工作区和旧账号迁移不在本阶段。

## 最新执行结果

**服务器阶段已完成并通过，真实 Mac 网页仍待联合验收。** [实际非 Secret 配置与恢复说明](../coordination/executed/A1/README.md)已回填。五个新服务均 Ready、当前 Pod 零重启，40 个预期对象创建完成；官方 Coder 仅 OIDC/禁止注册、两账号 IdP 五位密码、Lab 管理员仅 r8-admin，初始计算/Home 额度零、Home NOT_CONFIGURED，未发布模板/工作区或 Grant。只读资源已接真实三节点（含 CPU/内存 metrics、GPU 总量与 requests；逐卡显存/利用率未知）。

真实 HTTPS 协议 **19/19**，服务器最终检查 **17/17**；12PV+12PVC UID/spec/Bound 全部保持、旧11控制器仍停、3节点Ready。三个新候选库追加一份持久备份，8文件/7SHA/pg_restore目录验证过、0700/0600、999:999；非本次恢复或异地备份证明。

用户已两次成功执行 root 主机操作，镜像与真实新CA TLS已核验。现场修正仅限部署 command 与候选 IdP 内部来源：官方镜像自带 `coder server` entrypoint，已显式指定 `/opt/coder`；实际 Calico block 172.20.242.0/26 的认证必需 GET/POST 接口已精准放行。账号初始化对201返回码和协议工具无id确认表单的修订均在统筹操作/验收工具中，没改产品逻辑；基于真实 owner 检查点继续，没有重复建号。原31文件包保留，变化单独记录到 operational-overrides，详见已执行说明。

公开地址 `https://coder-candidate.lab.internal/lab/`；测试账号 r8-member、r8-admin，密码只在私有 `private/browser-accounts.json`，未写报告。真实浏览器尝试报 ERR_CONNECTION_CLOSED，未绕过 TLS。用户确认 macOS，已给公开 CA、钥匙串信任及两个 hosts 域名指向10.0.0.179的步骤。**不能将协议成功当成真实浏览器/网页视觉已验收。** 完成 Mac 配置后继续当前阶段，后续 Home/Runtime/工作区另行计划。

以下是执行前历史记录。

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
