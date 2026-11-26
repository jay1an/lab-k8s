# R22K：真实 Agent、SSH、网页终端及 VS Code Web 访问通过

2026-11-26，新加坡时间。用户确认单镜像导入后，统筹在原完整试点授权内发布 Runtime 和受控公网网关配置，实际 namespace egress 已变为唯一 `192.168.1.205/32 → TCP443`；随后激活已成功导入的同模板新版本。未改 Caddy、TLS、宿主路由、旧 NFS、Policy 准入范围或用户预算。

## 发布事实

- Runtime 已 Ready，image/flag/env 三项精确更新，四 owner、POD_NAME、八份 PVC UID/spec、门户保持；结束时发布入口只读复核仍通过。
- 模板仍是 `lab-cpu-small` / `68050cc3-94a0-4f31-95ba-8cefacb957fd`，active 为 `e4438569-8a58-40f8-a4c7-f04670f7946d`，名称 `r22k-gateway-205`。复用原上传源和全部变量，只将网关变量改为 `.205`；镜像环境未改、无下载/新工作区镜像构建。
- 已有 r22a `r22-home-a1`（workspace `4945fe6b-a34f-4723-8049-e24395c2ee13`）经普通成员正常 OIDC/CSRF 会话显式使用新 template_version_id 启动，规格仍1CPU/2Gi，真实 Pod hostAliases 为 `.205`。

## 实际验证

| 检查 | 结果 |
| --- | --- |
| 官方 Agent | 真正 connected，lifecycle ready，Agent由正式HTTPS下载/注册，不跳CA/TLS |
| 普通用户 SSH | 官方同版本 Coder CLI，用r22a自己的会话和现有CA实连，执行Python成功；username=r22a、UID/GID31011、HOME=/home/r22a |
| 持久化 | 上轮Longhorn Home中的 `from-a1` 文件经真实用户SSH读回，内容不变 |
| 网页终端 | 正式 `/api/v2/workspaceagents/{agent}/pty`，同源Cookie+受信CA的真实WSS连接，执行随机标记和id命令，收到标记及UID31011；并非只读终端HTML |
| 终端隔离 | B自己的独立登录会话请求同一有效PTY地址，HTTP404，未升级或收到终端数据 |
| VS Code Web | 门户连接API给出ready的owner-only code-server链接，正常用户HTTP200返回实际编辑器HTML |
| 编辑器隔离 | B自己的会话访问A相同编辑器链接，HTTP404 |
| 结束清理 | 两次连接验证均经正常Coder停止；三个测试workspace最终全stopped、无运行Pod；累计六条试点reservation全RELEASED，两名用户CPU/RAM/workspace使用与预留均零 |

SSH、Web Terminal、编辑器请求都使用普通测试成员身份；本轮连接证据不靠kubectl exec替代。Node ws只复用本机已装依赖，Cookie仅内存/子进程环境且只发到指定Coder域名，无代理、无跳TLS；用户B用独立CookieJar。维护模板的官方owner会话已退出，临时回环Coder进程由既有finally回收。

## 保留与边界

两新Home仍READY：r22a 1Gi、r22b 2Gi，文件、手动NAS备份和正确成功时间保留。旧两用户Home仍control NFS100Gi，旧default与10.0.0.179兼容路由保留。旧workspace3aaf7f16…保护409没有被清账本或改旧对象，本轮六条新预留均正常释放。

这关闭了当前CPU开发试点的连接阻断，**不代表真实GPU/JupyterLab/桌面VSCode客户端、自动备份、旧Home迁移、NAS公共目录权限或所有新用户自动接入都通过**。新账号的公开CA自动投影尚未产品化；两试点namespace已按已有源操作器配置。VSCode Web本轮验证真实页面响应和用户隔离，交互编辑及中文界面体验留用户网页验收。

新建工作区会使用新active模板；已有旧工作区默认保留旧版本，须通过正常“更新模板/更新工作区”流程再启动，不自动改运行中Pod。r22-home-a1已是新版本，可用r22a登录门户后启动体验；A2/B1仍保留旧版，先更新再用。无需再派worker或重复存储/NAS矩阵。

## 证据与操作器

证据在 `target/prepare-home-r22f/evidence/`：gateway-agent-connected、gateway-owner-ssh、gateway-connections、gateway-access-passed、gateway-web-terminal-socket、gateway-web-access-passed、r22k-final-summary、r22k-final-reservations及两成员r22k-final-usage。模板/服务发布证据在 `target/prepare-runtime-r22k/checks/`。凭据仅private0600/内存，不进Git/参数/输出。

新增可复现入口在 `deploy/coder-candidate/home-pilot-r22/operator/`：verify_agent_access.py、verify_web_pty.py、web_pty_check.cjs。验收已执行，当前工作区均停止；这些入口包含正常启动/停止，不应为截图或看旧日志而再次运行。进入用户网页联合验收，后续按实际反馈再定向派工。
